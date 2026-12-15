from apps.core.crud import ACTIVE_FILTER, Column, RecordCreateView, RecordListView, RecordUpdateView, quantity

from .forms import MaterialCategoryForm, RawMaterialForm
from .models import RawMaterial, RawMaterialCategory


class MaterialsViewMixin:
    url_namespace = "materials"
    nav_key = "materials"


class MaterialViewMixin(MaterialsViewMixin):
    model = RawMaterial
    form_class = RawMaterialForm
    url_prefix = "material"
    add_links = {"unit": ("catalog:unit_create", "Add a new unit")}


class MaterialListView(MaterialViewMixin, RecordListView):
    title = "Raw materials"
    description = "Materials and packing used to make bottles, such as preforms, caps and labels."
    columns = (
        Column("Code", "material_code"),
        Column("Name", "name"),
        Column("Category", "category"),
        Column("Unit", "unit.symbol"),
        Column("Minimum stock", "minimum_stock", quantity),
        Column("Active", "active"),
    )
    search_fields = ("material_code", "name")
    select_related = ("category", "unit")
    filters = (ACTIVE_FILTER,)
    related_links = (("Categories", "materials:category_list", "materials.view_rawmaterialcategory"),)


class MaterialCreateView(MaterialViewMixin, RecordCreateView):
    pass


class MaterialUpdateView(MaterialViewMixin, RecordUpdateView):
    pass


class CategoryViewMixin(MaterialsViewMixin):
    model = RawMaterialCategory
    form_class = MaterialCategoryForm
    url_prefix = "category"


class CategoryListView(CategoryViewMixin, RecordListView):
    back_link = ("Raw materials", "materials:material_list", "materials.view_rawmaterial")
    columns = (Column("Name", "name"), Column("Active", "active"))
    search_fields = ("name",)
    filters = (ACTIVE_FILTER,)


class CategoryCreateView(CategoryViewMixin, RecordCreateView):
    pass


class CategoryUpdateView(CategoryViewMixin, RecordUpdateView):
    pass
