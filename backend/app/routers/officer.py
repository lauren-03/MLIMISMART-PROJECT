"""Endpoints for the agricultural extension officer.

An officer is not an administrator. The administrator manages the system;
the officer is an agricultural professional who checks that what the
system tells farmers is actually sound, and whose corrections become
training signal for the next model.

The review happens after the advice has been sent, not before. A farmer
asking at six in the morning cannot wait for a human, so the system
answers immediately and the officer judges the answer afterwards. What
that review buys is not a gate on each message but a measured record of
how often the system is agronomically right, which no automatic metric
can supply.
"""
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ..data.locations import match as match_area
from ..database import get_db
from ..deps import get_current_officer
from ..models import (
    AdviceRequest, AdviceResponse, Farmer, HarvestRecord, Language, Role,
)
from ..schemas import FarmerEnrol, FarmerOut
from ..security import hash_password, password_problems

router = APIRouter(prefix="/api/officer", tags=["extension officer"])

VERDICTS = ("correct", "partly_correct", "incorrect")


class ReviewIn(BaseModel):
    verdict: str = Field(description="correct, partly_correct or incorrect")
    note: str | None = Field(default=None, max_length=2000)


class ReviewItem(BaseModel):
    response_id: int
    request_id: int
    question: str
    advice: str
    language: str
    urgency: str
    reasoning: str | None
    weather_summary: str | None
    location: str | None
    asked_at: datetime | None
    verdict: str | None
    note: str | None


@router.get("/summary")
def summary(days: int = Query(default=30, ge=1, le=365),
            db: Session = Depends(get_db),
            officer: Farmer = Depends(get_current_officer)):
    """Headline numbers for the officer's dashboard."""
    since = datetime.now(timezone.utc) - timedelta(days=days)

    total = db.scalar(select(func.count()).select_from(AdviceResponse)) or 0
    reviewed = db.scalar(
        select(func.count()).select_from(AdviceResponse)
        .where(AdviceResponse.review_verdict.is_not(None))) or 0
    mine = db.scalar(
        select(func.count()).select_from(AdviceResponse)
        .where(AdviceResponse.reviewed_by == officer.farmer_id)) or 0

    by_verdict = {v: 0 for v in VERDICTS}
    for verdict, count in db.execute(
            select(AdviceResponse.review_verdict, func.count())
            .where(AdviceResponse.review_verdict.is_not(None))
            .group_by(AdviceResponse.review_verdict)).all():
        if verdict in by_verdict:
            by_verdict[verdict] = count

    judged = sum(by_verdict.values())
    agreement = round(by_verdict["correct"] / judged, 3) if judged else None

    farmers_count = db.scalar(
        select(func.count()).select_from(Farmer)
        .where(Farmer.role == Role.FARMER, Farmer.is_active.is_(True))) or 0
    recent_questions = db.scalar(
        select(func.count()).select_from(AdviceRequest)
        .where(AdviceRequest.created_at >= since)) or 0

    return {
        "window_days": days,
        "active_farmers": farmers_count,
        "questions_in_window": recent_questions,
        "advice_total": total,
        "advice_reviewed": reviewed,
        "advice_awaiting_review": max(total - reviewed, 0),
        "reviewed_by_me": mine,
        "verdicts": by_verdict,
        # The share of reviewed advice an officer judged agronomically
        # correct. This is the system's accuracy as a professional sees
        # it, which is a different question from model accuracy.
        "officer_agreement_rate": agreement,
    }


@router.get("/queue", response_model=list[ReviewItem])
def queue(limit: int = Query(default=25, ge=1, le=100),
          reviewed: bool = Query(default=False,
                                 description="show already-reviewed advice"),
          db: Session = Depends(get_db),
          officer: Farmer = Depends(get_current_officer)):
    """Advice waiting to be checked, newest first."""
    query = (select(AdviceResponse, AdviceRequest, Farmer)
             .join(AdviceRequest,
                   AdviceRequest.request_id == AdviceResponse.request_id)
             .join(Farmer, Farmer.farmer_id == AdviceRequest.farmer_id,
                   isouter=True)
             .order_by(desc(AdviceResponse.response_id))
             .limit(limit))
    query = (query.where(AdviceResponse.review_verdict.is_not(None)) if reviewed
             else query.where(AdviceResponse.review_verdict.is_(None)))

    out = []
    for response, request, farmer in db.execute(query).all():
        out.append(ReviewItem(
            response_id=response.response_id,
            request_id=request.request_id,
            question=request.question,
            advice=response.advice,
            language=str(getattr(response.language, "value", response.language)),
            urgency=response.urgency,
            reasoning=response.reasoning,
            weather_summary=response.weather_summary,
            location=getattr(farmer, "location", None),
            asked_at=request.created_at,
            verdict=response.review_verdict,
            note=response.review_note,
        ))
    return out


@router.post("/review/{response_id}")
def review(response_id: int, body: ReviewIn,
           db: Session = Depends(get_db),
           officer: Farmer = Depends(get_current_officer)):
    """Record the officer's judgement on one piece of advice."""
    if body.verdict not in VERDICTS:
        raise HTTPException(status_code=422,
                            detail=f"verdict must be one of {VERDICTS}")
    response = db.get(AdviceResponse, response_id)
    if response is None:
        raise HTTPException(status_code=404, detail="Advice not found")
    if body.verdict != "correct" and not (body.note or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Say what was wrong. A correction without a reason "
                   "cannot improve the advice.")

    response.review_verdict = body.verdict
    response.review_note = (body.note or "").strip() or None
    response.reviewed_by = officer.farmer_id
    response.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    return {"response_id": response_id, "verdict": body.verdict,
            "reviewed_at": response.reviewed_at}


@router.get("/farmers")
def farmers(location: str | None = None,
            db: Session = Depends(get_db),
            officer: Farmer = Depends(get_current_officer)):
    """The growers an officer supports, with how recently each asked."""
    query = (select(Farmer).where(Farmer.role == Role.FARMER,
                                  Farmer.is_active.is_(True))
             .order_by(Farmer.name))
    if location:
        query = query.where(Farmer.location == location)

    out = []
    for farmer in db.scalars(query).all():
        last = db.scalar(
            select(func.max(AdviceRequest.created_at))
            .where(AdviceRequest.farmer_id == farmer.farmer_id))
        asked = db.scalar(
            select(func.count()).select_from(AdviceRequest)
            .where(AdviceRequest.farmer_id == farmer.farmer_id)) or 0
        out.append({
            "farmer_id": farmer.farmer_id,
            "name": farmer.name,
            "location": farmer.location,
            "language": str(getattr(farmer.language, "value", farmer.language)),
            "questions_asked": asked,
            "last_question": last,
        })
    return out


@router.post("/farmers", response_model=FarmerOut, status_code=201)
def enrol_farmer(payload: FarmerEnrol,
                 db: Session = Depends(get_db),
                 officer: Farmer = Depends(get_current_officer)):
    """Enrol a smallholder farmer on their behalf.

    Extension officers meet growers who have no smartphone and no way to
    register themselves. The officer takes their details in the field and
    sets a starter password, which the farmer changes once they sign in.

    The new account is always an ordinary farmer. An officer cannot create
    another officer, so this route cannot be used to spread the role.
    """
    phone = payload.phone
    if db.scalar(select(Farmer).where(Farmer.phone == phone)):
        raise HTTPException(
            status_code=409,
            detail="Someone is already registered with this phone number.")

    problems = password_problems(payload.password, name=payload.name, phone=phone)
    if problems:
        raise HTTPException(status_code=422, detail=problems[0])

    area = match_area(payload.location or "Thyolo")
    if not area:
        raise HTTPException(
            status_code=422,
            detail="Choose an area in Thyolo or Mulanje district.")

    farmer = Farmer(
        name=payload.name.strip(),
        phone=phone,
        password_hash=hash_password(payload.password),
        location=area,
        language=Language(payload.language),
        farm_size_ha=payload.farm_size_ha,
        years_farming=payload.years_farming,
        role=Role.FARMER,
        added_by=officer.farmer_id,
    )
    db.add(farmer)
    db.commit()
    db.refresh(farmer)
    return FarmerOut.model_validate(farmer)


@router.get("/topics")
def topics(days: int = Query(default=90, ge=1, le=365),
           db: Session = Depends(get_db),
           officer: Farmer = Depends(get_current_officer)):
    """What farmers have been asking about, so an officer can see patterns.

    This is the aggregated view an officer cannot get from field visits:
    which subject is coming up most often, across every grower at once.
    """
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.execute(
        select(AdviceRequest.topic, func.count())
        .where(AdviceRequest.created_at >= since)
        .group_by(AdviceRequest.topic)
        .order_by(desc(func.count()))).all()
    total = sum(count for _, count in rows) or 1
    return {
        "window_days": days,
        "total_questions": sum(count for _, count in rows),
        "topics": [{"topic": topic or "unclassified", "count": count,
                    "share": round(count / total, 3)} for topic, count in rows],
    }


@router.get("/harvests")
def harvests(days: int = Query(default=90, ge=1, le=365),
             db: Session = Depends(get_db),
             officer: Farmer = Depends(get_current_officer)):
    """Recent harvest records, so an officer can see yields by area."""
    cutoff = date.today() - timedelta(days=days)
    rows = db.execute(
        select(Farmer.location, func.count(HarvestRecord.id),
               func.sum(HarvestRecord.kg))
        .join(Farmer, Farmer.farmer_id == HarvestRecord.farmer_id)
        .where(HarvestRecord.harvest_date >= cutoff)
        .group_by(Farmer.location)
        .order_by(desc(func.sum(HarvestRecord.kg)))).all()
    return [{"location": location, "records": records,
             "total_kg": float(total or 0)} for location, records, total in rows]
