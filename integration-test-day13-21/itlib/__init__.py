"""集成测试基础设施（与被测系统解耦，可独立演进）。"""

from itlib.contract import CONTRACT_VERSION, DTO_FIELDS, ENUMS, ENDPOINTS, ERROR_CODES
from itlib.fixtures import DataStore
from itlib.http import ApiClient, Response, ServiceUnavailable
from itlib.validators import (
    assert_dto,
    assert_enum,
    assert_error_response,
    assert_iso8601,
    assert_money,
    assert_no_float_money,
    assert_page,
    assert_sorted_desc,
    assert_time_close,
    error_field_names,
)

__all__ = [
    "CONTRACT_VERSION",
    "DTO_FIELDS",
    "ENUMS",
    "ENDPOINTS",
    "ERROR_CODES",
    "ApiClient",
    "DataStore",
    "Response",
    "ServiceUnavailable",
    "assert_dto",
    "assert_enum",
    "assert_error_response",
    "assert_iso8601",
    "assert_money",
    "assert_no_float_money",
    "assert_page",
    "assert_sorted_desc",
    "assert_time_close",
    "error_field_names",
]