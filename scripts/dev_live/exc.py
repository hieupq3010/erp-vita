"""Ngoại lệ của shim `frappe` (tên + mã HTTP giống frappe.exceptions)."""

from __future__ import annotations


class FrappeException(Exception):
    http_status_code = 500


class ValidationError(FrappeException):
    http_status_code = 417


class PermissionError(FrappeException):  # noqa: A001  (tên giữ như frappe.PermissionError)
    http_status_code = 403


class AuthenticationError(FrappeException):
    http_status_code = 401


class DoesNotExistError(ValidationError):
    http_status_code = 404


class NameError(ValidationError):  # noqa: A001
    http_status_code = 409


class DuplicateEntryError(NameError):
    http_status_code = 409


class MandatoryError(ValidationError):
    http_status_code = 417


class LinkValidationError(ValidationError):
    http_status_code = 417


class UpdateAfterSubmitError(ValidationError):
    http_status_code = 417


class DocstatusTransitionError(ValidationError):
    http_status_code = 417


class Redirect(FrappeException):
    http_status_code = 301


class OperationalError(FrappeException):
    http_status_code = 500


# map_errors (vita_core.frappe_api) nhận ngoại lệ Frappe qua tên module gốc: khai như frappe.exceptions.
for _cls in list(globals().values()):
    if isinstance(_cls, type) and issubclass(_cls, FrappeException):
        _cls.__module__ = "frappe.exceptions"
