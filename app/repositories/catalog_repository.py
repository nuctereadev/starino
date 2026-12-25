from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product, ProductCategory, Supplier


class CatalogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def categories(self, *, active_only: bool = True) -> list[ProductCategory]:
        stmt = select(ProductCategory).order_by(ProductCategory.sort_order, ProductCategory.id)
        if active_only:
            stmt = stmt.where(ProductCategory.is_active.is_(True))
        return list((await self.session.execute(stmt)).scalars())

    async def get_category(self, category_id: int, *, lock: bool = False) -> ProductCategory | None:
        stmt = select(ProductCategory).where(ProductCategory.id == category_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_category_by_slug(self, slug: str) -> ProductCategory | None:
        return (
            await self.session.execute(select(ProductCategory).where(ProductCategory.slug == slug))
        ).scalar_one_or_none()

    async def products(
        self,
        *,
        category_id: int | None = None,
        active_only: bool = True,
        offset: int = 0,
        limit: int = 10,
    ) -> tuple[list[Product], int]:
        conditions = []
        if category_id is not None:
            conditions.append(Product.category_id == category_id)
        if active_only:
            conditions.extend([Product.is_active.is_(True), Product.deleted_at.is_(None)])
        total = int(
            (
                await self.session.execute(
                    select(func.count(Product.id)).where(*conditions)
                )
            ).scalar_one()
        )
        stmt = (
            select(Product)
            .where(*conditions)
            .order_by(Product.sort_order, Product.id)
            .offset(offset)
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).unique().scalars()), total

    async def get_product(self, product_id: int, *, lock: bool = False) -> Product | None:
        stmt = select(Product).where(Product.id == product_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).unique().scalar_one_or_none()

    async def create_category(self, **values) -> ProductCategory:
        obj = ProductCategory(**values)
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def create_product(self, **values) -> Product:
        obj = Product(**values)
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def suppliers(self, *, active_only: bool = False) -> list[Supplier]:
        stmt = select(Supplier).order_by(Supplier.id)
        if active_only:
            stmt = stmt.where(Supplier.is_active.is_(True))
        return list((await self.session.execute(stmt)).scalars())

    async def get_supplier(self, supplier_id: int, *, lock: bool = False) -> Supplier | None:
        stmt = select(Supplier).where(Supplier.id == supplier_id)
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_supplier_by_code(self, code: str) -> Supplier | None:
        return (
            await self.session.execute(select(Supplier).where(Supplier.code == code))
        ).scalar_one_or_none()

    async def create_supplier(self, **values) -> Supplier:
        obj = Supplier(**values)
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def count_products(self, *, active_only: bool = True) -> int:
        stmt = select(func.count(Product.id))
        if active_only:
            stmt = stmt.where(Product.is_active.is_(True), Product.deleted_at.is_(None))
        return int((await self.session.execute(stmt)).scalar_one())
