from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


EASYEDA_COMPONENT_URL = "https://easyeda.com/api/products/{lcsc}/components"
EASYEDA_SEARCH_URL = "https://pro.easyeda.com/api/v2/eda/product/search"
EASYEDA_STEP_URL = "https://modules.easyeda.com/qAxj6KHrDKw4blvCG8QJPs7Y/{uuid}"


class EasyEdaModelDownloadError(RuntimeError):
    """Raised when the optional STEP model cannot be downloaded."""


@dataclass(frozen=True)
class SearchResult:
    lcsc: str
    mpn: str
    manufacturer: str = ""
    package: str = ""
    description: str = ""
    stock: int | None = None
    has_footprint: bool = False
    has_3d: bool = False


class EasyEdaApi:
    def __init__(self, timeout: int = 30) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        retry = Retry(
            total=3,
            connect=3,
            read=2,
            status=3,
            backoff_factor=0.5,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET", "HEAD"}),
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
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

    @staticmethod
    def _footprint_data(package_detail: Any) -> dict[str, Any]:
        if not isinstance(package_detail, dict):
            return {}
        data = package_detail.get("dataStr")
        if isinstance(data, dict):
            return data
        if isinstance(data, str):
            try:
                parsed = json.loads(data)
            except (TypeError, ValueError):
                return {}
            return parsed if isinstance(parsed, dict) else {}
        return {}

    @classmethod
    def _component_capabilities(cls, result: dict[str, Any]) -> tuple[bool, bool]:
        package_detail = result.get("packageDetail")
        footprint_data = cls._footprint_data(package_detail)
        has_footprint = bool(package_detail and footprint_data)
        shapes = footprint_data.get("shape", [])
        has_3d = any(
            isinstance(shape, str) and shape.startswith("SVGNODE~")
            for shape in shapes
        )
        return has_footprint, has_3d

    @staticmethod
    def _product_capabilities(product: dict[str, Any]) -> tuple[bool, bool]:
        device_info = product.get("device_info")
        if not isinstance(device_info, dict):
            return False, False
        footprint_info = device_info.get("footprint_info")
        has_footprint = footprint_info is not None
        has_3d = (
            isinstance(footprint_info, dict)
            and footprint_info.get("model_3d") is not None
        )
        return has_footprint, has_3d

    def search(self, query: str) -> list[SearchResult]:
        query = query.strip()
        if not query:
            return []
        if self.is_lcsc(query):
            component = self.get_component(query.upper())
            result = component["result"]
            params = result.get("dataStr", {}).get("head", {}).get("c_para", {})
            has_footprint, has_3d = self._component_capabilities(result)
            return [
                SearchResult(
                    lcsc=query.upper(),
                    mpn=params.get("Manufacturer Part") or result.get("title", ""),
                    manufacturer=params.get("Manufacturer", ""),
                    package=params.get("package", ""),
                    description=result.get("description", ""),
                    has_footprint=has_footprint,
                    has_3d=has_3d,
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
            device_info = product.get("device_info")
            if not isinstance(device_info, dict):
                device_info = {}
            attributes = device_info.get("attributes")
            if not isinstance(attributes, dict):
                attributes = {}
            has_footprint, has_3d = self._product_capabilities(product)
            results.append(
                SearchResult(
                    lcsc=str(product.get("number", "")),
                    mpn=str(product.get("mpn", "")),
                    manufacturer=str(product.get("manufacturer", "")),
                    package=str(product.get("package") or attributes.get("Footprint") or ""),
                    description=str(
                        device_info.get("Description")
                        or device_info.get("description")
                        or product.get("description")
                        or ""
                    ),
                    stock=product.get("stock"),
                    has_footprint=has_footprint,
                    has_3d=has_3d,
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
        try:
            response = self.session.get(
                EASYEDA_STEP_URL.format(uuid=model_uuid), timeout=self.timeout
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise EasyEdaModelDownloadError(
                "Không tải được model 3D từ modules.easyeda.com sau khi đã thử lại. "
                "Symbol và footprint vẫn được import; hãy kiểm tra Internet/DNS hoặc thử lại sau."
            ) from exc
        if len(response.content) < 100:
            raise EasyEdaModelDownloadError(
                "Dữ liệu model 3D EasyEDA trả về không hợp lệ. "
                "Symbol và footprint vẫn được import; hãy thử lại sau."
            )
        return response.content

