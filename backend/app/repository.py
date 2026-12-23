from datetime import timezone

from sqlalchemy.orm import Session

from .database import insert_for
from .auth import utc_now
from .models import Profile
from .schemas import ProfileInput, ProfileResponse


def find_profile(db: Session, owner: str):
    return db.get(Profile, owner)


def save_profile(db: Session, owner: str, payload: ProfileInput):
    data, now = payload.model_dump(mode="json", by_alias=True), utc_now()
    statement = insert_for(db, Profile).values(session_hash=owner, payload=data, updated_at=now)
    db.execute(statement.on_conflict_do_update(
        index_elements=[Profile.session_hash], set_={"payload": data, "updated_at": now}
    ))
    db.commit()
    db.expire_all()
    return find_profile(db, owner)


def remove_profile(db: Session, profile: Profile):
    db.delete(profile)
    db.commit()


def profile_response(profile: Profile):
    return ProfileResponse(profile=ProfileInput.model_validate(profile.payload),
                           updatedAt=profile.updated_at.replace(tzinfo=timezone.utc))
