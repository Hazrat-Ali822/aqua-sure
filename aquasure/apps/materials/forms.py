from apps.catalog.forms import require_whole_if_counted
from apps.core.forms import MasterDataForm, NewChoice, NewChoiceMixin

from .models import RawMaterial, RawMaterialCategory


class MaterialCategoryForm(MasterDataForm):
    class Meta:
        model = RawMaterialCategory
        fields = ["name", "active"]


class RawMaterialForm(NewChoiceMixin, MasterDataForm):
    new_choices = (NewChoice("category", RawMaterialCategory, "category"),)

    class Meta:
        model = RawMaterial
        fields = [
            "material_code",
            "name",
            "category",
            "unit",
            "minimum_stock",
            "piece_weight_grams",
            "active",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("category", "unit")

    def clean(self):
        cleaned = super().clean()
        require_whole_if_counted(self, "minimum_stock", cleaned.get("unit"))
        return cleaned
