"""Existing CRM intake field contracts; no authorization or persistence."""
from datetime import date
from decimal import Decimal
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class CustomerInput(BaseModel):
    customer_name: str
    status: str = Field(default="新线索",min_length=1,max_length=100)
    customer_type: Optional[str] = None
    country_region: Optional[str] = None
    state: Optional[str] = Field(default=None,max_length=255)
    city: Optional[str] = None
    source: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=10000)
    expected_purchase_qty_g: Optional[Decimal] = Field(default=None,ge=0,max_digits=14,decimal_places=3)
    purchase_frequency: Optional[str] = Field(default=None,max_length=100)

    @field_validator('expected_purchase_qty_g',mode='before')
    @classmethod
    def quantity_is_not_boolean(cls,value):
        if isinstance(value,bool):raise ValueError('预计采购量必须是数字，不能是是否值')
        return value

class ActorInput(BaseModel):
    wecom_userid: str
    display_name: Optional[str] = None

class ContactInput(BaseModel):
    contact_name: str
    position: Optional[str] = None
    department: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    whatsapp: Optional[str] = None
    linkedin_url: Optional[str] = None
    preferred_contact_channel: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=10000)


class ActivityInput(BaseModel):
    activity_type: Optional[str] = None
    channel: Optional[str] = None

    raw_text: str
    ai_summary: Optional[str] = None

    product_name: Optional[str] = None
    subject: Optional[str] = None

    customer_request: Optional[str] = None

    demand_quantity_g: Optional[float] = None
    demand_unit: Optional[str] = None

    target_unit_price: Optional[float] = None
    target_price_currency: Optional[str] = None

    is_quoted: Optional[bool] = None
    quoted_unit_price: Optional[float] = None
    quote_currency: Optional[str] = None

    estimated_deal_amount: Optional[float] = None
    estimated_deal_currency: Optional[str] = None

    main_competitor: Optional[str] = None
    main_obstacle: Optional[str] = None

    next_action: Optional[str] = None
    next_followup_date: Optional[date] = None

    lost_reason: Optional[str] = None
    pause_reason: Optional[str] = None

    duration_minutes: Optional[int] = None
    is_effective: Optional[bool] = None
    is_sample_sent: Optional[bool] = None

    notes: Optional[str] = None

    salesperson: Optional[str] = None


class OpportunityInput(BaseModel):
    should_create_or_update: bool = False

    product_name: Optional[str] = None
    stage: Optional[str] = None
    expected_quantity_g: Optional[float] = None
    purchase_frequency: Optional[str] = None

    customer_supply_chain_role: Optional[str] = None
    purchase_source: Optional[str] = None
    purchase_specifications: Optional[str] = None
    unit: Optional[str] = None
    core_quality_kpi: Optional[str] = None

    decision_maker: Optional[str] = None
    customer_need: Optional[str] = None
    core_concern: Optional[str] = None
    next_action: Optional[str] = None
    expected_close_cycle: Optional[str] = None


class SalesIntake(BaseModel):
    actor: Optional[ActorInput] = None
    customer: CustomerInput
    contact: Optional[ContactInput] = None
    activity: ActivityInput
    opportunity: Optional[OpportunityInput] = None


