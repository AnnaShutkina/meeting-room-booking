from fastapi import Request
from fastapi.responses import JSONResponse
from uuid import uuid4
class DomainError(Exception):
    def __init__(self,status:int,code:str,message:str,details=None):
        self.status=status; self.code=code; self.message=message; self.details=details or []
async def domain_handler(request:Request, exc:DomainError):
    return JSONResponse(status_code=exc.status,content={"error":{"code":exc.code,"message":exc.message,"details":exc.details,"request_id":str(uuid4())}})
async def validation_handler(request,exc):
    details=[{"field":".".join(map(str,e["loc"])),"issue":e["type"],"message":e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422,content={"error":{"code":"VALIDATION_ERROR","message":"Ошибка валидации","details":details,"request_id":str(uuid4())}})
