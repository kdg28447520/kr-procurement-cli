"""Sample API rows and response envelopes shared by the tests."""

from __future__ import annotations

from typing import Any

import httpx

BID_ROW: dict[str, Any] = {
    "bidNtceNo": "R26BK0000001",
    "bidNtceOrd": "000",
    "bidNtceNm": "사무용 의자 구매",
    "ntceKindNm": "등록공고",
    "bidNtceDt": "2026-12-18 09:30:00",
    "ntceInsttNm": "테스트시청",
    "ntceInsttCd": "1234567",
    "dminsttNm": "테스트시청 재무과",
    "dminsttCd": "1234567",
    "bidMethdNm": "전자입찰",
    "cntrctCnclsMthdNm": "제한경쟁",
    "bidBeginDt": "2026-12-22 10:00:00",
    "bidClseDt": "2026-12-24 10:00:00",
    "opengDt": "2026-12-24 11:00:00",
    "presmptPrce": "18,500,000",
    "bdgtAmt": "20000000",
    "indstrytyNm": "가구제조업",
    "ntceSpecDocUrl1": "https://www.g2b.go.kr/example/1",
}

AWARD_ROW: dict[str, Any] = {
    "bidNtceNo": "R26BK0000001",
    "bidNtceOrd": "000",
    "bidNtceNm": "사무용 의자 구매",
    "dminsttNm": "테스트시청 재무과",
    "bidwinnrNm": "예시가구 주식회사",
    "bidwinnrBizno": "1234567890",
    "sucsfbidAmt": "16,280,000",
    "sucsfbidRate": "88",
    "prtcptCnum": "7",
    "rlOpengDt": "2026-12-24 11:00:00",
    "rgstDt": "2026-12-24 15:00:00",
}

ONBID_ROW: dict[str, Any] = {
    "cltrMngNo": "2026-0100-000001",
    "pbctCdtnNo": "4685522",
    "onbidCltrno": "1746406",
    "onbidPbancNo": "754512",
    "pbctNo": "9783113",
    "pbctNsq": "3",
    "onbidCltrNm": "서울특별시 강남구 역삼동 123 대지",
    "prptDivCd": "0007",
    "prptDivNm": "압류재산",
    "pbctStatCd": "0002",
    "pbctStatNm": "입찰진행중",
    "dspsMthodNm": "매각",
    "cltrUsgLclsCtgrNm": "부동산",
    "cltrUsgMclsCtgrNm": "토지",
    "lctnSdnm": "서울특별시",
    "lctnSggnm": "강남구",
    "lctnEmdNm": "역삼동",
    "apslEvlAmt": "1510000000",
    "lowstBidPrcIndctCont": "953089200",
    "usbdNft": "2",
    "cltrBidBgngDt": "202601021000",
    "cltrBidEndDt": "202601081600",
    "pvctTrgtYn": "N",
    "ltnoPnu": "1168010100101230001",
}


def envelope(
    items: Any,
    *,
    total: int | None = None,
    page: int = 1,
    rows: int = 100,
    code: str = "00",
    message: str = "NORMAL SERVICE.",
) -> dict[str, Any]:
    """Build the data.go.kr response envelope around ``items``."""
    return {
        "response": {
            "header": {"resultCode": code, "resultMsg": message},
            "body": {
                "items": {"item": items} if items else "",
                "numOfRows": rows,
                "pageNo": page,
                "totalCount": len(items) if total is None else total,
            },
        }
    }


class Recorder:
    """MockTransport handler that records requests and replays canned responses."""

    def __init__(self, *responses: dict[str, Any] | httpx.Response) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        index = min(len(self.requests) - 1, len(self.responses) - 1)
        response = self.responses[index]
        if isinstance(response, httpx.Response):
            return httpx.Response(
                response.status_code,
                content=response.content,
                headers=response.headers,
                request=request,
            )
        return httpx.Response(200, json=response, request=request)
