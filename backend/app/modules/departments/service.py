"""
app/modules/departments/service.py

Business logic layer. Routers never talk to the repository directly —
they go through the service, which is where validation rules that need
more than Pydantic (e.g. uniqueness against the DB) and cross-entity
orchestration live. This is also the layer unit tests target, using a
fake/in-memory repository instead of a real DB (see tests/test_departments.py).
"""

from app.core.exceptions import ConflictError, NotFoundError
from app.modules.departments.repository import DepartmentRepository
from app.modules.departments.schemas import DepartmentCreate, DepartmentUpdate


class DepartmentService:
    def __init__(self, repository: DepartmentRepository):
        self.repository = repository

    async def create_department(self, data: DepartmentCreate):
        existing = await self.repository.get_by_name(data.name)
        if existing is not None:
            raise ConflictError(f"Department '{data.name}' already exists.", field="name")
        return await self.repository.create(name=data.name, description=data.description)

    async def get_department(self, department_id: int):
        department = await self.repository.get_by_id(department_id)
        if department is None:
            raise NotFoundError(f"Department {department_id} not found.")
        return department

    async def list_departments(self, offset: int, limit: int):
        return await self.repository.list(offset=offset, limit=limit)

    async def update_department(self, department_id: int, data: DepartmentUpdate):
        department = await self.get_department(department_id)

        if data.name and data.name != department.name:
            existing = await self.repository.get_by_name(data.name)
            if existing is not None:
                raise ConflictError(f"Department '{data.name}' already exists.", field="name")

        update_fields = data.model_dump(exclude_unset=True)
        return await self.repository.update(department, **update_fields)

    async def delete_department(self, department_id: int):
        department = await self.get_department(department_id)
        return await self.repository.soft_delete(department)
