from pydantic import BaseModel


class WsTicketOut(BaseModel):
    ticket: str
    expires_in: int  # seconds