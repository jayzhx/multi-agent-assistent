from dataclasses import dataclass
from typing import Any, Dict, Protocol


@dataclass
class SupplierResult:
    confirmation_no: str
    payload: Dict[str, Any]


class SupplierGateway(Protocol):
    def book(self, request: Dict[str, Any]) -> SupplierResult:
        ...

    def update(self, request: Dict[str, Any]) -> Dict[str, Any]:
        ...

    def cancel(self, request: Dict[str, Any]) -> Dict[str, Any]:
        ...


class DatabaseSupplierGateway:
    """旧本地适配器只保留兼容入口，不生成虚构的供应商确认号。"""

    def book(self, request: Dict[str, Any]) -> SupplierResult:
        raise RuntimeError("当前数据库未配置供应商接口，无法执行供应商下单。")

    def update(self, request: Dict[str, Any]) -> Dict[str, Any]:
        raise RuntimeError("当前数据库未配置供应商接口，无法执行供应商改订。")

    def cancel(self, request: Dict[str, Any]) -> Dict[str, Any]:
        raise RuntimeError("当前数据库未配置供应商接口，无法执行供应商取消。")


gateways: Dict[str, SupplierGateway] = {}
database_gateway = DatabaseSupplierGateway()


def register_supplier_gateway(supplier_code: str, gateway: SupplierGateway) -> None:
    gateways[supplier_code] = gateway


def get_supplier_gateway(supplier_code: str) -> SupplierGateway:
    if supplier_code.startswith("DB_"):
        return gateways.get(supplier_code, database_gateway)
    gateway = gateways.get(supplier_code)
    if gateway is None:
        raise RuntimeError(f"供应商 {supplier_code} 尚未配置真实接口适配器。")
    return gateway
