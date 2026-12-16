"""Extract Shenzhen tourism points and district geometry from a Geofabrik OSM PBF."""

import argparse
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd
import pyogrio
from shapely import make_valid
from shapely.geometry import mapping


DATA = Path(__file__).resolve().parent
SHENZHEN_RELATION = '3464353'
BOUNDS = (113.65, 22.35, 114.70, 22.9)
DISTRICTS = {'福田区', '罗湖区', '盐田区', '南山区', '宝安区', '龙岗区', '龙华区', '坪山区', '光明区', '大鹏新区'}
TOURISM = {'attraction': '游览景点', 'museum': '博物馆与展馆', 'gallery': '博物馆与展馆', 'theme_park': '主题乐园与动物场馆', 'zoo': '主题乐园与动物场馆', 'aquarium': '主题乐园与动物场馆', 'viewpoint': '自然风光与观景点', 'artwork': '人文与艺术景观'}
HISTORIC = {'archaeological_site', 'castle', 'city_gate', 'fort', 'memorial', 'monument', 'ruins', 'citywalls'}
TAGS_PATTERN = re.compile(r'"([^"\\]+)"=>"((?:[^"\\]|\\.)*)"')
POI_COLUMNS = ['poi_id', 'name', 'category', 'district', 'latitude', 'longitude', 'source_url', 'name_osm', 'name_en', 'osm_tag', 'coordinate_kind']


def tags(text: object) -> dict[str, str]:
    if not isinstance(text, str):
        return {}
    return {key: value.replace(r'\"', '"').replace(r'\\', '\\') for key, value in TAGS_PATTERN.findall(text)}


def display_name(original: object, other_tags: dict[str, str]) -> str:
    name = other_tags.get('name:zh-Hans') or other_tags.get('name:zh') or original or ''
    return name.strip() if isinstance(name, str) else ''


def category_for(item_tags: dict[str, str]) -> tuple[str, str]:
    tourism = item_tags.get('tourism', '')
    leisure = item_tags.get('leisure', '')
    historic = item_tags.get('historic', '')
    natural = item_tags.get('natural', '')
    if leisure in {'park', 'garden', 'nature_reserve'}:
        return '公园绿地', f'leisure={leisure}'
    if tourism in TOURISM:
        return TOURISM[tourism], f'tourism={tourism}'
    if historic in HISTORIC:
        return '人文与艺术景观', f'historic={historic}'
    if natural in {'beach', 'peak', 'hot_spring', 'cave_entrance', 'cape'}:
        return '自然风光与观景点', f'natural={natural}'
    return '', ''


def source_id(row, polygon: bool) -> tuple[str, str]:
    if not polygon:
        return 'node', str(row.osm_id)
    if isinstance(row.osm_id, str):
        return 'relation', row.osm_id
    return 'way', str(row.osm_way_id)


def norm(text: str) -> str:
    return re.sub(r'[^\w\u3400-\u9fff]', '', unicodedata.normalize('NFKC', text)).lower()


def build_regions(polygons):
    city = polygons.loc[polygons['osm_id'].eq(SHENZHEN_RELATION), 'geometry']
    if len(city) != 1:
        raise ValueError(f'Expected one Shenzhen boundary relation, found {len(city)}.')

    regions = {}
    for row in polygons.loc[polygons['boundary'].eq('administrative')].itertuples(index=False):
        info = tags(row.other_tags)
        name = display_name(row.name, info)
        if name not in DISTRICTS:
            continue
        geometry = make_valid(row.geometry)
        if name not in regions or regions[name][0].area < geometry.area:
            regions[name] = (geometry, str(row.osm_id))

    return make_valid(city.iloc[0]), regions


def get_district(point, regions: dict) -> str:
    matches = [name for name, (geometry, _) in regions.items() if geometry.covers(point)]
    if not matches:
        return ''
    return min(matches, key=lambda name: regions[name][0].area)


def extract_rows(city, regions, points, polygons):
    output = []
    metro = []
    for frame, polygon in ((points, False), (polygons, True)):
        for row in frame.itertuples(index=False):
            item_tags = tags(row.other_tags)
            if polygon:
                for k in ('tourism', 'historic', 'leisure', 'natural'):
                    v = getattr(row, k)
                    if isinstance(v, str):
                        item_tags[k] = v

            name = display_name(row.name, item_tags)
            if not name or item_tags.get('access') in {'private', 'no'}:
                continue
            category, osm_tag = category_for(item_tags)
            subway = item_tags.get('railway') == 'station' and (item_tags.get('station') == 'subway' or item_tags.get('subway') == 'yes')
            if not category and not subway:
                continue
            if row.geometry is None or row.geometry.is_empty:
                continue
            point = row.geometry.representative_point() if polygon else row.geometry
            if not city.covers(point):
                continue

            osm_type, osm_id = source_id(row, polygon)
            item = {'poi_id': f'{osm_type}/{osm_id}', 'name': name, 'category': category, 'district': get_district(point, regions), 'latitude': round(point.y, 7), 'longitude': round(point.x, 7), 'source_url': f'https://www.openstreetmap.org/{osm_type}/{osm_id}', 'name_osm': row.name, 'name_en': item_tags.get('name:en', ''), 'osm_tag': osm_tag, 'coordinate_kind': '面内代表点' if polygon else 'OSM 节点'}
            if category:
                output.append(item)
            if subway:
                metro.append(item | {'category': '地铁站', 'osm_tag': 'railway=station; station=subway'})

    return output, metro


def same_site(left: dict, right: dict) -> bool:
    return abs(left['latitude'] - right['latitude']) <= 0.001 and abs(left['longitude'] - right['longitude']) <= 0.0011


def deduplicate(items: list[dict]) -> list[dict]:
    retained = {}
    for item in sorted(items, key=lambda r: (r['coordinate_kind'] != '面内代表点', r['poi_id'])):
        key = (norm(item['name']), item['category'])
        sample = retained.setdefault(key, [])
        if not any(same_site(item, previous) for previous in sample):
            sample.append(item)
    return sorted((item for group in retained.values() for item in group), key=lambda r: (r['district'], r['category'], r['name']))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pbf', type=Path)
    parser.add_argument('--output', type=Path, default=DATA)
    args = parser.parse_args()

    # Reading only named features and applying Shenzhen's municipal geometry keeps the city sample reproducible.
    print('Reading OSM polygons', flush=True)
    polygons = pyogrio.read_dataframe(args.pbf, layer='multipolygons', bbox=BOUNDS, columns=['osm_id', 'osm_way_id', 'name', 'boundary', 'tourism', 'leisure', 'historic', 'natural', 'other_tags'], where="name IS NOT NULL AND (boundary = 'administrative' OR tourism IS NOT NULL OR leisure IS NOT NULL OR historic IS NOT NULL OR natural IS NOT NULL)")
    city, regions = build_regions(polygons)
    print(f'{len(polygons)} named polygons, {len(regions)} Shenzhen district geometries', flush=True)
    print('Reading OSM points', flush=True)
    points = pyogrio.read_dataframe(args.pbf, layer='points', bbox=BOUNDS, columns=['osm_id', 'name', 'other_tags'], where="name IS NOT NULL AND (other_tags LIKE '%tourism%' OR other_tags LIKE '%leisure%' OR other_tags LIKE '%historic%' OR other_tags LIKE '%natural%' OR other_tags LIKE '%railway%')")
    print(f'{len(points)} named point candidates', flush=True)
    pois, metro = extract_rows(city, regions, points, polygons)
    print(f'{len(pois)} matched Shenzhen points before deduplication', flush=True)

    args.output.mkdir(parents=True, exist_ok=True)
    for filename, rows in (('pois.csv', pois), ('metro.csv', metro)):
        items = deduplicate(rows)
        pd.DataFrame(items, columns=POI_COLUMNS).to_csv(args.output / filename, index=False, encoding='utf-8-sig')
        print(f'Wrote {len(items)} rows to {filename}', flush=True)

    features = []
    for name, (geometry, osm_id) in sorted(regions.items()):
        properties = {'district': name, 'source_url': f'https://www.openstreetmap.org/relation/{osm_id}'}
        features.append({'type': 'Feature', 'properties': properties, 'geometry': mapping(geometry.simplify(0.00012, preserve_topology=True))})
    (args.output / 'districts.geojson').write_text(json.dumps({'type': 'FeatureCollection', 'features': features}, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
