from datetime import datetime, date
from pydantic import BaseModel, Field, ConfigDict
class Credentials(BaseModel):
    username:str
    password:str
class ResourceIn(BaseModel):
    name:str=Field(min_length=1,max_length=120)
    capacity:int=Field(ge=1,le=500)
    is_active:bool=True
    equipment:list[str]=[]
class ResourceOut(BaseModel):
    model_config=ConfigDict(from_attributes=True)
    id:int; name:str; capacity:int; is_active:bool; equipment:str=""; created_at:datetime
class BookingIn(BaseModel):
    resource_id:int
    starts_at:datetime
    ends_at:datetime
    comment:str|None=None
class BookingOut(BaseModel):
    model_config=ConfigDict(from_attributes=True)
    id:int; resource_id:int; user_id:int; starts_at:datetime; ends_at:datetime
    status:str; comment:str|None; created_at:datetime; calendar_data_stale:bool
class TokenOut(BaseModel):
    access_token:str
    token_type:str="bearer"
class EquipmentFilter(BaseModel):
    equipment:list[str]
class Pagination(BaseModel):
    total: int
    limit: int
    offset: int
    has_more: bool

class ResourceList(BaseModel):
    data: list[ResourceOut]
    pagination: Pagination