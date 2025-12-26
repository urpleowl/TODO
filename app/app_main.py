import uvicorn
from fastapi import FastAPI, HTTPException, Query, Path, status, Depends
from typing import Any, Dict, Optional, List
from sqlalchemy import create_engine, select, or_
from sqlalchemy.orm import declarative_base, mapped_column, Mapped, Session
from sqlalchemy.types import Integer, String, Boolean
import datetime
from pydantic import BaseModel, Field, field_validator


DATABASE_URL = "sqlite:///./lab.db"
engine = create_engine(DATABASE_URL, echo=False, future=True)
Base = declarative_base()


# SQLAlchemy ORM модель
class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    details: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    is_done: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[int] = mapped_column(Integer, default=1)
    due_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "details": self.details,
            "is_done": self.is_done,
            "priority": self.priority,
            "due_date": self.due_date,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


Base.metadata.create_all(engine)


# Pydantic модели для валидации
class TaskBase(BaseModel):
    title: str = Field(..., min_length=3, description="Название задачи (минимум 3 символа)")
    details: Optional[str] = Field(None, description="Подробное описание задачи")
    is_done: bool = Field(False, description="Статус выполнения")
    priority: int = Field(1, ge=1, le=3, description="Приоритет: 1-низкий, 2-средний, 3-высокий")
    due_date: Optional[str] = Field(None, description="Дедлайн в формате ISO 8601")

    @field_validator('title')
    @classmethod
    def validate_title(cls, v: str) -> str:
        v_clean = v.strip()
        if len(v_clean) < 3:
            raise ValueError('Title must be at least 3 characters long after trimming spaces')
        return v_clean

    @field_validator('due_date')
    @classmethod
    def validate_due_date(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            try:
                datetime.datetime.fromisoformat(v.replace('Z', '+00:00'))
            except ValueError:
                raise ValueError('Invalid ISO 8601 date format')
        return v


class TaskCreate(TaskBase):
    pass


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=3, description="Название задачи (минимум 3 символа)")
    details: Optional[str] = Field(None, description="Подробное описание задачи")
    is_done: Optional[bool] = Field(None, description="Статус выполнения")
    priority: Optional[int] = Field(None, ge=1, le=3, description="Приоритет: 1-низкий, 2-средний, 3-высокий")
    due_date: Optional[str] = Field(None, description="Дедлайн в формате ISO 8601")

    @field_validator('title')
    @classmethod
    def validate_title(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            v_clean = v.strip()
            if len(v_clean) < 3:
                raise ValueError('Title must be at least 3 characters long after trimming spaces')
            return v_clean
        return v

    @field_validator('due_date')
    @classmethod
    def validate_due_date(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            try:
                datetime.datetime.fromisoformat(v.replace('Z', '+00:00'))
            except ValueError:
                raise ValueError('Invalid ISO 8601 date format')
        return v


class TaskResponse(TaskBase):
    id: int
    created_at: str
    updated_at: Optional[str]

    class Config:
        from_attributes = True


app = FastAPI(
    title="TODO List API",
    version="1.0.0",
    description="API для управления задачами TODO-листа с валидацией Pydantic"
)


# Зависимость для получения сессии БД
def get_db():
    db = Session(engine)
    try:
        yield db
    finally:
        db.close()


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok"}


@app.get("/tasks", response_model=List[TaskResponse], tags=["tasks"])
def list_tasks(
    q: Optional[str] = Query(None, description="поиск по названию и описанию"),
    is_done: Optional[bool] = Query(None, description="фильтр по статусу выполнения"),
    priority: Optional[int] = Query(None, ge=1, le=3, description="фильтр по приоритету (1,2,3)"),
    due_before: Optional[str] = Query(None, description="дедлайн до (ISO формат)"),
    due_after: Optional[str] = Query(None, description="дедлайн после (ISO формат)"),
    sort: str = Query("created_at", description="поле для сортировки: created_at, due_date, priority"),
    order: str = Query("asc", description="порядок: asc/desc"),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    db: Session = Depends(get_db)
):
    # Валидация параметров сортировки
    if sort not in {"created_at", "due_date", "priority"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid sort parameter. Allowed values: created_at, due_date, priority"
        )

    if order not in {"asc", "desc"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid order parameter. Allowed values: asc, desc"
        )

    stmt = select(Task)

    if q:
        ql = f"%{q.lower()}%"
        stmt = stmt.where(or_(Task.title.ilike(ql), Task.details.ilike(ql)))

    if is_done is not None:
        stmt = stmt.where(Task.is_done == is_done)

    if priority is not None:
        stmt = stmt.where(Task.priority == priority)

    if due_before:
        stmt = stmt.where(Task.due_date <= due_before)

    if due_after:
        stmt = stmt.where(Task.due_date >= due_after)

    # Сортировка
    sort_column = getattr(Task, sort)
    if order == "desc":
        stmt = stmt.order_by(sort_column.desc())
    else:
        stmt = stmt.order_by(sort_column.asc())

    stmt = stmt.offset(offset).limit(limit)
    tasks = db.scalars(stmt).all()
    return tasks


@app.get("/tasks/{task_id}", response_model=TaskResponse, tags=["tasks"])
def get_task(task_id: int = Path(ge=1), db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


@app.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED, tags=["tasks"])
def create_task(task_data: TaskCreate, db: Session = Depends(get_db)):
    now_iso = datetime.datetime.now().isoformat(timespec='seconds')
    task = Task(
        title=task_data.title,
        details=task_data.details,
        is_done=task_data.is_done,
        priority=task_data.priority,
        due_date=task_data.due_date,
        created_at=now_iso,
        updated_at=None,
    )

    db.add(task)
    db.commit()
    db.refresh(task)
    return task


@app.put("/tasks/{task_id}", response_model=TaskResponse, tags=["tasks"])
def update_task(task_id: int, task_data: TaskUpdate, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    update_data = task_data.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        if field == 'is_done':
            task.is_done = bool(value)
        else:
            setattr(task, field, value)

    task.updated_at = datetime.datetime.now().isoformat(timespec='seconds')

    db.commit()
    db.refresh(task)
    return task


@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["tasks"])
def delete_task(task_id: int = Path(ge=1), db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    db.delete(task)
    db.commit()
    return None


if __name__ == "__main__":
    uvicorn.run("app_main:app", host="0.0.0.0", port=8000, reload=True)