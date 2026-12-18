# kr-procurement-cli — 한국어 안내

공공데이터포털([data.go.kr](https://www.data.go.kr/))의 공식 오픈API를 사용해
**나라장터 입찰공고·낙찰**과 **온비드 공매 물건**을 조회하는 파이썬 라이브러리이자
CLI입니다. 조달청·한국자산관리공사가 운영하는 공식 소프트웨어는 아닙니다.

영문 전체 문서는 [README.md](README.md)를 참고하세요.

## 설치

```console
git clone https://github.com/kdg28447520/kr-procurement-cli.git
cd kr-procurement-cli
python -m pip install .
```

파이썬 3.10 이상이 필요하고, 실행에 필요한 의존성은 `httpx` 하나뿐입니다.
(아직 PyPI에는 배포하지 않았습니다.)

## 인증키 발급

1. data.go.kr에서 무료 회원가입
2. 아래 4개 서비스를 활용신청 (자동 승인, 무료, 개발계정 하루 1,000회)

   | 데이터 | 서비스 |
   | --- | --- |
   | 입찰공고 | 조달청_나라장터 입찰공고정보서비스 |
   | 낙찰결과 | 조달청_나라장터 낙찰정보서비스 |
   | 온비드 부동산 | 한국자산관리공사_온비드 부동산 물건목록 조회서비스 |
   | 온비드 동산 | 한국자산관리공사_온비드 동산 물건목록 조회서비스 |

3. 인증키를 환경변수로 지정합니다. **이 프로그램은 이 환경변수로만 키를 읽습니다.**

   ```console
   export DATA_GO_KR_API_KEY="발급받은키"
   ```

   `.env` 파일을 쓰려면 `cp .env.example .env` 후 값을 채우고 `--env-file .env`를
   붙입니다. "Encoding" 키와 "Decoding" 키 모두 사용할 수 있습니다.

## CLI 예시

```console
# 사흘 안에 마감되는 물품 공고 중 24시간 내 마감만
kr-proc g2b bids --category goods --days 3 --closing-within 24

# 키워드로 찾아 CSV로 저장
kr-proc g2b bids --keyword 의자 --days 7 --format csv --out bids.csv

# 용역 낙찰결과 (낙찰업체·금액·낙찰률)
kr-proc g2b awards --category service --days 7 --format ndjson

# 서울 압류·기타일반재산 공매 물건
kr-proc onbid items --property-type seized,general --sido 서울특별시 --limit 50

# 동산(불용품) 1천만 원 이하
kr-proc onbid items --kind movable --property-type obsolete --max-price 10000000
```

주요 옵션:

| 옵션 | 설명 |
| --- | --- |
| `--format table\|csv\|json\|ndjson` | 출력 형식 (기본: 표, 한글 폭 정렬) |
| `--out 파일경로` | 표준출력 대신 파일로 저장 |
| `--limit N` | N건에서 중단 |
| `--columns a,b` | 특정 열만 출력 |
| `--keyword` / `--exclude` | 키워드 포함 / 제외 (반복 지정 가능, 내부 필터) |
| `--agency` / `--region` | 기관 / 지역 필터 |
| `--min-amount` / `--max-amount` | 금액 범위(원) |
| `--closing-within HOURS` | 마감까지 N시간 이내 |
| `--open-only` | 이미 마감된 건 제외 |

## 파이썬에서 쓰기

```python
from kr_procurement import ApiClient, G2BBidNoticeClient, RecordFilter

with ApiClient() as client:  # DATA_GO_KR_API_KEY 사용
    notices = G2BBidNoticeClient(client).iter_notices(
        category="goods", days=3, keyword="의자", max_rows=200
    )
    for notice in RecordFilter(closing_within_hours=24).apply(notices):
        print(notice.notice_no, notice.title, notice.bid_close_dt, notice.estimated_price)
```

```python
from kr_procurement import ApiClient, OnbidClient

with ApiClient() as client:
    for item in OnbidClient(client).iter_items(property_types=["seized"], sido="서울특별시"):
        print(item.item_no, item.name, item.min_bid_price, item.discount_rate())
```

## 알아 둘 점

* **조회 기간은 7일 단위**입니다. 공공데이터포털이 2026년 11월 10일부터 모든
  오퍼레이션의 조회기간을 7일로 제한했는데, 이 프로그램은 긴 기간을 자동으로 나눠
  요청하고 중복을 제거합니다. `--days 30`도 그대로 동작합니다.
* **온비드 물건목록은 "현재 입찰 중·예정" 물건만** 돌려줍니다. 낙찰·유찰·취소된
  물건은 목록에서 사라지므로 이력 조회용이 아닙니다.
* `pvctTrgtYn`(수의계약 가능 여부)은 **한 번에 한 값만** 받습니다. 경쟁입찰(`N`)과
  수의계약가능(`Y`)을 모두 보려면 두 번 호출해야 합니다.
* **하루 호출 한도**는 서비스별 1,000회입니다. `--pace 0.2`로 간격을 두고, 넓은 기간을
  훑을 때는 API 검색조건(`--search-agency`, `--min-price` 등)을 함께 쓰세요.
* 인증키는 저장소에 커밋되지 않으며, 로그·`repr()`에도 출력되지 않습니다.

## 데이터 출처

* 조달청 나라장터 입찰공고정보서비스 · 낙찰정보서비스
* 한국자산관리공사 온비드 부동산·동산 물건목록 조회서비스

모두 공공데이터포털을 통해 제공되며 무료, 이용허락범위 "제한 없음"입니다. 재배포 시
출처를 표시하고, 최신 이용 조건은 각 데이터 페이지를 확인하세요.

## 라이선스

코드는 [MIT](LICENSE)입니다. 이 라이선스는 저장소의 코드에 적용되며, 조회한 데이터에는
적용되지 않습니다.
