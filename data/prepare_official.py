"""Normalize the frozen municipal park workbooks and A-grade attraction roster."""

import argparse
from pathlib import Path
import unicodedata

import pandas as pd


DATA = Path(__file__).resolve().parent
RAW = DATA / 'raw'
PARK_SOURCES = {
    2024: 'https://cgj.sz.gov.cn/zwgk/tjsj/content/post_12224458.html',
    2025: 'https://cgj.sz.gov.cn/zwgk/tjsj/content/post_12811935.html',
}
ATTRACTIONS_SOURCE = 'https://wtl.sz.gov.cn/ggfw/lyl/jqjdylb/'
DISTRICT_PATTERN = r'(深汕特别合作区|大鹏新区|福田区|罗湖区|盐田区|南山区|宝安区|龙岗区|龙华区|坪山区|光明区)'


def clean_text(values: pd.Series) -> pd.Series:
    return values.astype('string').str.replace(r'\s+', ' ', regex=True).str.strip()


def read_parks(year: int) -> pd.DataFrame:
    frame = pd.read_excel(RAW / f'parks_{year}.xls', header=1).rename(columns={
        '序号': 'source_number',
        '公园名称': 'name',
        '管理部门': 'management_department',
        '公园大类': 'park_type_original',
        '公园地址': 'address',
        '面积（公顷）': 'area_ha',
    })
    frame = frame[['source_number', 'name', 'management_department', 'park_type_original', 'address', 'area_ha']].copy()
    for column in ('name', 'management_department', 'park_type_original', 'address'):
        frame[column] = clean_text(frame[column])

    frame['source_number'] = pd.to_numeric(frame['source_number'], errors='raise').astype(int)
    frame['park_id'] = str(year) + '-' + frame['source_number'].astype(str).str.zfill(4)
    frame['park_type'] = frame['park_type_original'].replace({'自然公园': '自然郊野公园'})
    frame['area_ha'] = pd.to_numeric(frame['area_ha'], errors='coerce')
    address_district = frame['address'].str.extract(DISTRICT_PATTERN, expand=False)
    department_district = frame['management_department'].str.extract(DISTRICT_PATTERN, expand=False)
    frame['district'] = address_district.fillna(department_district)
    frame['district_basis'] = '未明确'
    frame.loc[address_district.notna(), 'district_basis'] = '公园地址'
    frame.loc[address_district.isna() & department_district.notna(), 'district_basis'] = '管理部门'
    frame.loc[address_district.notna() & department_district.notna() & (address_district != department_district), 'district_basis'] = '公园地址（管理部门所在区不同）'

    # The source explicitly names both districts and locates the proposed entrance in Guangming.
    crossing = frame['name'].eq('光明森林公园') & frame['address'].str.contains('横跨光明和龙华', na=False)
    frame.loc[crossing, 'district'] = '光明区'
    frame.loc[crossing, 'district_basis'] = '公园地址（跨区，以拟设主入口归区）'
    frame['year'] = year
    frame['source_url'] = PARK_SOURCES[year]

    assert frame['park_id'].is_unique
    assert len(frame) == {2024: 1320, 2025: 1350}[year]
    return frame[['park_id', 'name', 'district', 'park_type', 'address', 'area_ha', 'year', 'source_url', 'park_type_original', 'district_basis', 'source_number', 'management_department']]


def read_attractions() -> pd.DataFrame:
    table = pd.read_html(RAW / 'attractions.html', match='评定等级', header=0, encoding='utf-8')[0]
    frame = table.rename(columns={
        '序号': 'source_number',
        '景区名称': 'rated_entity',
        '景区名称.1': 'name',
        '地址': 'address',
        '评定等级': 'grade',
        '评定时间': 'assessment_year',
        '备注': 'remarks',
    })
    for column in ('rated_entity', 'name', 'address', 'grade', 'remarks'):
        frame[column] = clean_text(frame[column])

    frame['attraction_id'] = 'A-' + frame['source_number'].astype(str).str.zfill(2)
    frame['parent_attraction'] = frame['rated_entity'].where(frame['rated_entity'] != frame['name'])
    frame['district'] = frame['address'].str.extract(DISTRICT_PATTERN, expand=False)
    frame['assessment_year'] = frame['assessment_year'].astype('string').str.extract(r'(\d{4})', expand=False).astype('Int64')
    frame['source_url'] = ATTRACTIONS_SOURCE
    assert frame['attraction_id'].is_unique
    assert len(frame) == 20
    return frame[['attraction_id', 'name', 'district', 'grade', 'address', 'source_url', 'assessment_year', 'parent_attraction', 'remarks', 'rated_entity']]


def join_attraction_coordinates(attractions: pd.DataFrame, pois: pd.DataFrame) -> pd.DataFrame:
    reviews = pd.read_csv(RAW / 'attraction_coordinate_review.csv', dtype={'poi_id': 'string'})
    coordinates = pois[['poi_id', 'latitude', 'longitude', 'source_url', 'coordinate_kind']].rename(columns={'source_url': 'coordinate_source'})
    reviews = reviews.merge(coordinates, on='poi_id', how='left', validate='many_to_one', suffixes=('', '_poi'))
    for column in ('latitude', 'longitude', 'coordinate_source', 'coordinate_kind'):
        reviews[column] = reviews[column].fillna(reviews.pop(f'{column}_poi'))
    attractions = attractions.merge(reviews, on='attraction_id', how='left', validate='one_to_one')
    assert attractions[['latitude', 'longitude', 'coordinate_source']].notna().all().all()
    return attractions


def join_park_coordinates(parks: pd.DataFrame, pois: pd.DataFrame) -> pd.DataFrame:
    def name_key(values: pd.Series) -> pd.Series:
        return clean_text(values).map(lambda value: unicodedata.normalize('NFKC', value) if isinstance(value, str) else '').str.replace(r'\s+', '', regex=True).str.lower()

    parks = parks.assign(match_name=name_key(parks['name']))
    park_pois = pois.loc[pois['category'].eq('公园绿地')].copy()
    park_pois['match_name'] = name_key(park_pois['name'])
    park_pois = park_pois.drop_duplicates(['district', 'match_name'], keep=False)
    coordinates = park_pois[['district', 'match_name', 'poi_id', 'latitude', 'longitude', 'source_url']].rename(columns={'source_url': 'coordinate_source'})
    return parks.merge(coordinates, on=['district', 'match_name'], how='left', validate='many_to_one').drop(columns=['match_name'])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pois', type=Path, default=DATA / 'pois.csv')
    parser.add_argument('--output', type=Path, default=DATA)
    args = parser.parse_args()
    parks = pd.concat([read_parks(year) for year in PARK_SOURCES], ignore_index=True)
    attractions = read_attractions()
    pois = pd.read_csv(args.pois, dtype={'poi_id': 'string'})
    parks = join_park_coordinates(parks, pois)
    attractions = join_attraction_coordinates(attractions, pois)
    args.output.mkdir(parents=True, exist_ok=True)
    parks.to_csv(args.output / 'parks.csv', index=False, encoding='utf-8-sig')
    attractions.to_csv(args.output / 'attractions.csv', index=False, encoding='utf-8-sig')
    print(f'Wrote {len(parks)} park-year rows ({parks.latitude.notna().sum()} exact-name coordinate matches) and {len(attractions)} geocoded attraction rows.')


if __name__ == '__main__':
    main()
