from abc import ABC, abstractmethod


class BloodLinkError(Exception, ABC):
    def __init__(self, message: str):
        super().__init__(message)
        self._message = message

    @abstractmethod
    def user_message(self) -> str:
        pass

    @abstractmethod
    def http_status(self) -> int:
        pass


class ValidationError(BloodLinkError):
    def user_message(self) -> str: return self._message
    def http_status(self) -> int: return 400


class DuplicateRecordError(BloodLinkError):
    def user_message(self) -> str: return self._message
    def http_status(self) -> int: return 409


class AuthenticationError(BloodLinkError):
    def user_message(self) -> str: return self._message
    def http_status(self) -> int: return 401


class AccountLockedError(BloodLinkError):
    def user_message(self) -> str: return self._message
    def http_status(self) -> int: return 423


class RecordNotFoundError(BloodLinkError):
    def user_message(self) -> str: return self._message
    def http_status(self) -> int: return 404


class DonorNotEligibleError(BloodLinkError):
    def user_message(self) -> str: return self._message
    def http_status(self) -> int: return 400


class RequestClosedError(BloodLinkError):
    def user_message(self) -> str: return self._message
    def http_status(self) -> int: return 400


class InvalidVisitCodeError(BloodLinkError):
    def user_message(self) -> str: return self._message
    def http_status(self) -> int: return 400


class UnverifiedHospitalError(BloodLinkError):
    def user_message(self) -> str: return self._message
    def http_status(self) -> int: return 403


class DatabaseError(BloodLinkError):
    def user_message(self) -> str: return "Something went wrong, please try again"
    def http_status(self) -> int: return 500