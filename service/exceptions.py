"""Typed domain exceptions raised by StudyPilot services."""

class StudyPilotError(Exception):
    """Base exception for application service errors."""

class ValidationError(StudyPilotError):
    """Raised when input arguments or domain invariants fail validation."""

class AuthError(StudyPilotError):
    """Raised when authentication fails due to invalid credentials."""

    def __init__(
        self,
        message:str,
        attempts_left:int|None=None,
        unknown_user:bool=False,
    )->None:
        """Store friendly message along with remaining-attempt and unknown-user flags."""
        super().__init__(message)
        self.attempts_left=attempts_left
        self.unknown_user=unknown_user

class LockedError(AuthError):
    """Raised when repeated failed logins temporarily lock an account."""

    def __init__(self,message:str,retry_after:int=60)->None:
        """Store lockout message and retry delay in seconds."""
        super().__init__(message,attempts_left=0,unknown_user=False)
        self.retry_after=retry_after
