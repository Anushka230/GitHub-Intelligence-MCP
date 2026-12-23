from pydantic import BaseModel


class AuthStatus(BaseModel):
    auth_required: bool
    authenticated: bool  # true when no key is needed, or the key that was sent is right
