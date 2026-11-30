from apps.core.forms import MasterDataForm

from .models import RawMaterial, RawMaterialCategory


class MaterialCategoryForm(MasterDataForm):
    class Meta:
        model = RawMaterialCategory
        fields = ["name", "active"]


class RawMaterialForm(MasterDataForm):
    class Meta:
        model = RawMaterial
        fields = ["material_code", "name", "category", "unit", "minimum_stock", "active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("category", "unit")
