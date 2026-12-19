from datetime import datetime,timedelta,timezone
import jwt
from pwdlib import PasswordHash
from src.config import settings
passwords=PasswordHash.recommended()
def hash_password(value): return passwords.hash(value)
def verify_password(value,hashed): return passwords.verify(value,hashed)
def make_token(user_id:int):
    return jwt.encode({"sub":str(user_id),"exp":datetime.now(timezone.utc)+timedelta(hours=12)},settings.secret_key,algorithm="HS256")
def decode_token(token):
    try: return int(jwt.decode(token,settings.secret_key,algorithms=["HS256"])["sub"])
    except Exception: return None
