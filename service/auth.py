"""Local salted PBKDF2 authentication, lockout, and recovery-code service."""

from config import get_logger,LOGS_DIR
from dataclasses import dataclass
from hashlib import pbkdf2_hmac
from hmac import compare_digest
from pathlib import Path
from re import compile as re_compile
from re import sub as re_sub
from repository.store import create_user,get_user_by_id,get_user_by_username,purge_user_data,update_last_login,update_user_password,update_user_recovery
from secrets import choice,token_bytes
from service.exceptions import AuthError,LockedError,ValidationError
from time import monotonic

_logger=get_logger("auth")
_USERNAME_RE=re_compile(r"^[A-Za-z0-9_]{3,20}$")
_PBKDF2_ITERATIONS=200000
_SALT_BYTES=16
_RECOVERY_ALPHABET="ABCDEFGHJKMNPQRSTUVWXYZ23456789"

@dataclass(frozen=True)
class UserProfile:
    """Public profile view of an authenticated local user (never holds secrets)."""

    id:int
    username:str
    display_name:str
    created_at:str
    last_login:str|None=None

@dataclass(frozen=True)
class RegisterResult:
    """Registration outcome carrying the user profile and one-time recovery code."""

    profile:UserProfile
    recovery_code:str

    @property
    def id(self)->int:
        """Delegate user ID for compatibility."""
        return self.profile.id

    @property
    def username(self)->str:
        """Delegate username for compatibility."""
        return self.profile.username

    @property
    def display_name(self)->str:
        """Delegate display name for compatibility."""
        return self.profile.display_name

    @property
    def created_at(self)->str:
        """Delegate creation timestamp for compatibility."""
        return self.profile.created_at

    @property
    def last_login(self)->str|None:
        """Delegate last login timestamp for compatibility."""
        return self.profile.last_login

def _scrub_username_from_logs(username:str)->None:
    """Remove log lines referencing a deleted username from data/logs."""
    if not username or not LOGS_DIR.is_dir():
        return
    for log_file in LOGS_DIR.glob("*.log*"):
        if not log_file.is_file():
            continue
        try:
            lines=log_file.read_text(encoding="utf-8",errors="replace").splitlines(keepends=True)
            filtered=[ln for ln in lines if username not in ln]
            if len(filtered)!=len(lines):
                with log_file.open("r+",encoding="utf-8",errors="replace") as fh:
                    fh.seek(0)
                    fh.writelines(filtered)
                    fh.truncate()
        except OSError:
            pass

def _hash_secret(secret:str,salt_hex:str)->str:
    """Derive PBKDF2-HMAC-SHA256 digest hex string from secret and hex salt."""
    digest=pbkdf2_hmac("sha256",secret.encode("utf-8"),bytes.fromhex(salt_hex),_PBKDF2_ITERATIONS)
    return digest.hex()

def _validate_password(password:str)->None:
    """Enforce password length >= 8 with at least one letter and one digit."""
    if len(password)<8 or not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        raise ValidationError("Password must be at least 8 characters and include a letter and a digit.")

def _generate_recovery_code()->str:
    """Generate a 16-char grouped XXXX-XXXX-XXXX-XXXX code without ambiguous chars."""
    raw="".join(choice(_RECOVERY_ALPHABET) for _ in range(16))
    return f"{raw[0:4]}-{raw[4:8]}-{raw[8:12]}-{raw[12:16]}"

def _normalize_recovery_code(code:str)->str:
    """Normalize recovery code to uppercase alphanumeric without dashes or spaces."""
    return re_sub(r"[\s-]+","",code).upper()

class AuthService:
    """Manages local registration, login, lockout, password change, and recovery codes."""

    def __init__(
        self,
        db_path:Path|None=None,
        lock_threshold:int=5,
        lock_seconds:float=60.0,
    )->None:
        """Initialize auth service against configured or custom SQLite database."""
        self._db_path=db_path
        self._lock_threshold=int(lock_threshold)
        self._lock_seconds=float(lock_seconds)
        self._current_user:UserProfile|None=None
        self._failures:dict[str,int]={}
        self._locked_until:dict[str,float]={}

    @property
    def current_user(self)->UserProfile|None:
        """Return currently signed-in user profile or None."""
        return self._current_user

    def _check_lockout(self,uname:str,now:float)->None:
        """Raise LockedError if uname is currently locked out."""
        locked_until=self._locked_until.get(uname,0.0)
        if now<locked_until:
            remaining=max(1,int(locked_until-now+0.999))
            raise LockedError(
                f"Too many failed attempts. Try again in {remaining}s.",
                retry_after=remaining,
            )
        if locked_until:
            self._locked_until.pop(uname,None)
            self._failures.pop(uname,None)

    def _record_failure(self,uname:str,now:float)->int:
        """Increment failure counter and lock account once threshold is reached."""
        fails=self._failures.get(uname,0)+1
        self._failures[uname]=fails
        if fails>=self._lock_threshold:
            self._locked_until[uname]=now+self._lock_seconds
            _logger.warning("Locked login for user '%s' for %.0fs",uname,self._lock_seconds)
            secs=int(self._lock_seconds)
            raise LockedError(
                f"Account locked for {secs}s after {fails} failed attempts.",
                retry_after=secs,
            )
        return max(0,self._lock_threshold-fails)

    def register(self,username:str,display_name:str,password:str)->RegisterResult:
        """Validate credentials, store salted PBKDF2 password+recovery hashes, and return one-time code."""
        uname=username.strip()
        if not _USERNAME_RE.match(uname):
            raise ValidationError("Username must be 3-20 characters of letters, digits, or underscore.")
        dname=display_name.strip()
        if not dname:
            raise ValidationError("Display name cannot be empty.")
        _validate_password(password)
        if get_user_by_username(uname,db_path=self._db_path) is not None:
            raise ValidationError("Username already exists.")

        pw_salt=token_bytes(_SALT_BYTES).hex()
        pw_hash=_hash_secret(password,pw_salt)

        if uname=="demo":
            rec_code=""
            rec_salt=None
            rec_hash=None
        else:
            rec_code=_generate_recovery_code()
            rec_salt=token_bytes(_SALT_BYTES).hex()
            rec_hash=_hash_secret(_normalize_recovery_code(rec_code),rec_salt)

        row=create_user(
            uname,
            dname,
            pw_salt,
            pw_hash,
            recovery_salt=rec_salt,
            recovery_hash=rec_hash,
            db_path=self._db_path,
        )
        _logger.info("Registered local user '%s'",uname)
        profile=UserProfile(
            id=int(row["id"]),
            username=str(row["username"]),
            display_name=str(row["display_name"]),
            created_at=str(row["created_at"]),
            last_login=row["last_login"],
        )
        return RegisterResult(profile=profile,recovery_code=rec_code)

    def login(self,username:str,password:str)->UserProfile:
        """Authenticate username and password with constant-time check and lockout."""
        uname=username.strip()
        now=monotonic()
        self._check_lockout(uname,now)

        row=get_user_by_username(uname,db_path=self._db_path)
        if row is None:
            raise AuthError(f"No account found for '{uname}'.",unknown_user=True)

        candidate=_hash_secret(password,str(row["salt"]))
        if not compare_digest(candidate,str(row["password_hash"])):
            left=self._record_failure(uname,now)
            raise AuthError(f"Incorrect password. {left} attempts left.",attempts_left=left)

        self._failures.pop(uname,None)
        self._locked_until.pop(uname,None)
        login_ts=update_last_login(int(row["id"]),db_path=self._db_path)
        profile=UserProfile(
            id=int(row["id"]),
            username=str(row["username"]),
            display_name=str(row["display_name"]),
            created_at=str(row["created_at"]),
            last_login=login_ts,
        )
        self._current_user=profile
        _logger.info("User '%s' signed in",uname)
        return profile

    def reset_password(self,username:str,recovery_code:str,new_password:str)->str:
        """Verify recovery code, rotate password+recovery code hashes, and return new code."""
        uname=username.strip()
        if uname=="demo":
            raise ValidationError("The demo account has no recovery code. Use 'Continue as Demo Student' to reset or sign in.")

        now=monotonic()
        self._check_lockout(uname,now)
        _validate_password(new_password)

        norm_code=_normalize_recovery_code(recovery_code)
        row=get_user_by_username(uname,db_path=self._db_path)
        valid=False
        if row is not None and row.get("recovery_salt") and row.get("recovery_hash") and len(norm_code)==16:
            candidate=_hash_secret(norm_code,str(row["recovery_salt"]))
            valid=compare_digest(candidate,str(row["recovery_hash"]))

        if not valid:
            self._record_failure(uname,now)
            raise AuthError("Invalid username or recovery code.")

        self._failures.pop(uname,None)
        self._locked_until.pop(uname,None)

        new_pw_salt=token_bytes(_SALT_BYTES).hex()
        new_pw_hash=_hash_secret(new_password,new_pw_salt)
        new_code=_generate_recovery_code()
        new_rec_salt=token_bytes(_SALT_BYTES).hex()
        new_rec_hash=_hash_secret(_normalize_recovery_code(new_code),new_rec_salt)
        update_user_password(
            int(row["id"]),
            new_pw_salt,
            new_pw_hash,
            recovery_salt=new_rec_salt,
            recovery_hash=new_rec_hash,
            rotate_recovery=True,
            db_path=self._db_path,
        )
        _logger.info("Reset password with recovery code for '%s'",uname)
        return new_code

    def change_password(self,user_id:int,old_password:str,new_password:str)->None:
        """Verify old password, reject unchanged password, and store new salted PBKDF2 hash."""
        row=get_user_by_id(user_id,db_path=self._db_path)
        if row is None:
            raise AuthError("User account not found.")
        candidate=_hash_secret(old_password,str(row["salt"]))
        if not compare_digest(candidate,str(row["password_hash"])):
            raise AuthError("Current password is incorrect.")
        _validate_password(new_password)
        if old_password==new_password:
            raise ValidationError("New password must be different from current password.")

        new_salt=token_bytes(_SALT_BYTES).hex()
        new_hash=_hash_secret(new_password,new_salt)
        update_user_password(user_id,new_salt,new_hash,rotate_recovery=False,db_path=self._db_path)
        _logger.info("Changed password for user_id=%d",user_id)

    def regenerate_recovery_code(self,user_id:int,password:str)->str:
        """Verify password and generate/store a fresh recovery code for legacy or rotated accounts."""
        row=get_user_by_id(user_id,db_path=self._db_path)
        if row is None:
            raise AuthError("User account not found.")
        candidate=_hash_secret(password,str(row["salt"]))
        if not compare_digest(candidate,str(row["password_hash"])):
            raise AuthError("Current password is incorrect.")

        new_code=_generate_recovery_code()
        rec_salt=token_bytes(_SALT_BYTES).hex()
        rec_hash=_hash_secret(_normalize_recovery_code(new_code),rec_salt)
        update_user_recovery(user_id,rec_salt,rec_hash,db_path=self._db_path)
        _logger.info("Regenerated recovery code for user_id=%d",user_id)
        return new_code

    def has_recovery_code(self,user_id:int)->bool:
        """Return True when user_id has a stored recovery code hash."""
        row=get_user_by_id(user_id,db_path=self._db_path)
        return bool(row is not None and row.get("recovery_hash"))

    def delete_account(self,user_id:int,password:str)->None:
        """Verify password and atomically delete user data while preserving events triggers."""
        row=get_user_by_id(user_id,db_path=self._db_path)
        if row is None:
            raise AuthError("User account not found.")
        uname=str(row["username"])
        if uname=="demo":
            raise AuthError("The demo account cannot be deleted.")

        now=monotonic()
        self._check_lockout(uname,now)
        candidate=_hash_secret(password,str(row["salt"]))
        if not compare_digest(candidate,str(row["password_hash"])):
            left=self._record_failure(uname,now)
            raise AuthError(f"Incorrect password. {left} attempts left.",attempts_left=left)

        self._failures.pop(uname,None)
        self._locked_until.pop(uname,None)

        purge_user_data(user_id,db_path=self._db_path)

        if self._current_user is not None and self._current_user.id==user_id:
            self._current_user=None
        _scrub_username_from_logs(uname)

    def logout(self)->None:
        """Clear the active signed-in user session."""
        self._current_user=None
