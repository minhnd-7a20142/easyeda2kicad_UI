from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

import requests


EASYEDA_COMPONENT_URL = "https://easyeda.com/api/products/{lcsc}/components"
EASYEDA_SEARCH_URL = "https://pro.easyeda.com/api/v2/eda/product/search"
EASYEDA_STEP_URL = "https://modules.easyeda.com/qAxj6KHrDKw4blvCG8QJPs7Y/{uuid}"


@dataclass(frozen=True)
class SearchResult:
    lcsc: str
    mpn: str
    manufacturer: str = ""
    package: str = ""
    description: str = ""
    stock: int | None = None


class EasyEdaApi:
    def __init__(self, timeout: int = 30) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept-Encoding": "gzip, deflate",
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/142.0.0.0 Safari/537.36"
                ),
            }
        )

    @staticmethod
    def is_lcsc(value: str) -> bool:
        return bool(re.fullmatch(r"C\d+", value.strip(), flags=re.IGNORECASE))

    def search(self, query: str) -> list[SearchResult]:
        query = query.strip()
        if not query:
            return []
        if self.is_lcsc(query):
            component = self.get_component(query.upper())
            result = component["result"]
            params = result.get("dataStr", {}).get("head", {}).get("c_para", {})
            return [
                SearchResult(
                    lcsc=query.upper(),
                    mpn=params.get("Manufacturer Part") or result.get("title", ""),
                    manufacturer=params.get("Manufacturer", ""),
                    package=params.get("package", ""),
                    description=result.get("description", ""),
                )
            ]

        headers = {
            "Referer": "https://pro.easyeda.com/editor",
            "Origin": "https://pro.easyeda.com",
            "X-Requested-With": "XMLHttpRequest",
        }
        response = self.session.post(
            EASYEDA_SEARCH_URL,
            params={"keyword": query},
            json={"codes": query},
            headers=headers,
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        products = payload.get("result", {}).get("productList", [])
        results: list[SearchResult] = []
        for product in products:
            results.append(
                SearchResult(
                    lcsc=str(product.get("number", "")),
                    mpn=str(product.get("mpn", "")),
                    manufacturer=str(product.get("manufacturer", "")),
                    package=str(product.get("package", "")),
                    description=str(product.get("description", "")),
                    stock=product.get("stock"),
                )
            )
        return [item for item in results if item.lcsc]

    def get_component(self, lcsc: str) -> dict[str, Any]:
        lcsc = lcsc.strip().upper()
        response = self.session.get(
            EASYEDA_COMPONENT_URL.format(lcsc=lcsc),
            params={"version": "6.4.19.5"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("success") or not payload.get("result"):
            raise ValueError(f"EasyEDA không trả về dữ liệu cho {lcsc}")
        return payload

    def download_step(self, model_uuid: str) -> bytes:
        response = self.session.get(
            EASYEDA_STEP_URL.format(uuid=model_uuid), timeout=self.timeout
        )
        response.raise_for_status()
        if len(response.content) < 100:
            raise ValueError("Dữ liệu STEP tải về không hợp lệ")
        return response.content

