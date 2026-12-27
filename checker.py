import json
import re
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Dict, List, Optional


@dataclass
class SizeStatus:
    size: str
    in_stock: bool
    availability_raw: str
    sku: Optional[str] = None
    price: Optional[str] = None
    currency: Optional[str] = None


@dataclass
class CheckResult:
    url: str
    checked_at: str
    product_name: str
    price: Optional[str]
    currency: Optional[str]
    target_size: str
    target_in_stock: bool
    sizes: List[SizeStatus]
    error: Optional[str] = None

    def to_dict(self) -> dict:
        data = asdict(self)
        return data


def parse_product_group_json_ld(html: str, url: str, target_size: str) -> Optional[CheckResult]:
    """Extract size availability from Zara's ProductGroup JSON-LD script tags."""
    scripts = re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html,
        re.DOTALL | re.IGNORECASE,
    )
    now = datetime.now(timezone.utc).isoformat()
    target_norm = target_size.strip().upper()

    for raw in scripts:
        try:
            data = json.loads(raw.strip())
        except json.JSONDecodeError:
            continue

        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict) or item.get("@type") != "ProductGroup":
                continue

            product_name = item.get("name", "Zara Product")
            variants = item.get("hasVariant", [])
            sizes: List[SizeStatus] = []
            target_in_stock = False
            overall_price = None
            overall_currency = None

            for variant in variants:
                if not isinstance(variant, dict):
                    continue
                size_label = str(variant.get("size", "")).strip()
                if not size_label:
                    # Fallback: parse trailing size from variant name
                    name_parts = str(variant.get("name", "")).rsplit(" - ", 1)
                    if len(name_parts) == 2:
                        size_label = name_parts[1].strip()

                offers = variant.get("offers", {})
                if isinstance(offers, list) and offers:
                    offers = offers[0]
                availability = str(offers.get("availability", ""))
                in_stock = "instock" in availability.lower()
                price = str(offers.get("price")) if offers.get("price") is not None else None
                currency = offers.get("priceCurrency")
                sku = variant.get("sku")

                if overall_price is None and price is not None:
                    overall_price = price
                    overall_currency = currency

                sizes.append(
                    SizeStatus(
                        size=size_label,
                        in_stock=in_stock,
                        availability_raw=availability,
                        sku=sku,
                        price=price,
                        currency=currency,
                    )
                )
                if size_label.upper() == target_norm and in_stock:
                    target_in_stock = True

            if sizes:
                return CheckResult(
                    url=url,
                    checked_at=now,
                    product_name=product_name,
                    price=overall_price,
                    currency=overall_currency,
                    target_size=target_size,
                    target_in_stock=target_in_stock,
                    sizes=sizes,
                )

    return None


def check_zara_stock(url: str, target_size: str = "S", headless: bool = True, timeout_ms: int = 30000) -> CheckResult:
    """Open the Zara product page in Playwright Chromium and check target size availability."""
    now = datetime.now(timezone.utc).isoformat()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return CheckResult(
            url=url,
            checked_at=now,
            product_name="Zara Product",
            price=None,
            currency=None,
            target_size=target_size,
            target_in_stock=False,
            sizes=[],
            error="Playwright is not installed. Run: pip install playwright && playwright install chromium",
        )

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=headless)
            context = browser.new_context(
                locale="en-IE",
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1280, "height": 800},
            )
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            # Wait briefly for client-side hydration / JSON-LD or product DOM
            try:
                page.wait_for_selector('script[type="application/ld+json"]', state="attached", timeout=15000)
            except Exception:
                pass
            page.wait_for_timeout(2000)

            html = page.content()
            parsed = parse_product_group_json_ld(html, url, target_size)
            if parsed is not None:
                browser.close()
                return parsed

            # Fallback: inspect DOM size buttons if JSON-LD wasn't present
            title = page.title() or "Zara Product"
            body_text = page.inner_text("body") if page.locator("body").count() > 0 else ""
            browser.close()

            if "verify" in body_text.lower() or "access denied" in body_text.lower():
                return CheckResult(
                    url=url,
                    checked_at=now,
                    product_name=title,
                    price=None,
                    currency=None,
                    target_size=target_size,
                    target_in_stock=False,
                    sizes=[],
                    error="Blocked by site verification/bot protection. Try setting headless=false in config.json.",
                )

            return CheckResult(
                url=url,
                checked_at=now,
                product_name=title,
                price=None,
                currency=None,
                target_size=target_size,
                target_in_stock=False,
                sizes=[],
                error="Could not find product size data on the page.",
            )
    except Exception as exc:
        return CheckResult(
            url=url,
            checked_at=now,
            product_name="Zara Product",
            price=None,
            currency=None,
            target_size=target_size,
            target_in_stock=False,
            sizes=[],
            error=str(exc),
        )
