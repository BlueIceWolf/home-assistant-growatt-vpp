"""Verify local images through the HA integration and Marketplace brand views."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image
import homeassistant
from homeassistant.core import HomeAssistant
from homeassistant.components import brands
from homeassistant.components.marketplace.repositories.base import RepositoryManifest

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components/growatt_vpp"
BRAND = COMPONENT / "brand"


class BrandFilesTests(unittest.TestCase):
    def test_png_assets_cover_both_themes_and_resolutions(self):
        for prefix in ("", "dark_"):
            for suffix,size in (("",256),("@2x",512)):
                with self.subTest(prefix=prefix,suffix=suffix), Image.open(BRAND/f"{prefix}icon{suffix}.png") as icon:
                    self.assertEqual(icon.format,"PNG")
                    self.assertEqual(icon.size,(size,size))
                    self.assertEqual(icon.mode,"RGBA")
                    self.assertEqual(icon.getpixel((0,0))[3],0)
                with Image.open(BRAND/f"{prefix}logo{suffix}.png") as logo:
                    self.assertEqual(logo.format,"PNG")
                    self.assertGreater(logo.width,logo.height)
                    self.assertTrue((128 if size==256 else 256) <= logo.height <= size)

    def test_marketplace_manifest_and_category_are_supported(self):
        manifest=json.loads((COMPONENT/"manifest.json").read_text())
        repository=RepositoryManifest.from_dict(json.loads((ROOT/"hacs.json").read_text()))
        self.assertEqual(repository.name,manifest["name"])
        categories=json.loads((Path(homeassistant.__file__).parent/"generated/integration_categories.json").read_text())
        valid=set()
        for category in categories:
            valid.add(category["slug"])
            valid.update(f'{category["slug"]}.{child["slug"]}' for child in category.get("subcategories",[]))
        self.assertTrue(all(category in valid for category in manifest["categories"]))


class BrandViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_integration_and_marketplace_serve_local_images_without_cdn(self):
        with tempfile.TemporaryDirectory() as directory:
            hass=HomeAssistant(directory)
            component=SimpleNamespace(has_branding=True,file_path=COMPONENT)
            request=SimpleNamespace(query={})
            with patch.object(brands,"async_get_custom_components",AsyncMock(return_value={"growatt_vpp":component})):
                for view_class in (brands.BrandsIntegrationView,brands.BrandsMarketplaceView):
                    view=view_class(hass)
                    view._authenticate=Mock()
                    view._get_image_data=AsyncMock(side_effect=AssertionError("CDN must not be used"))
                    for filename in ("icon.png","dark_icon@2x.png","logo.png","dark_logo@2x.png"):
                        with self.subTest(view=view_class.__name__,filename=filename):
                            response=await view.get(request,"growatt_vpp",filename)
                            self.assertEqual(response.status,200)
                            self.assertEqual(response.content_type,"image/png")
                            self.assertEqual(response.body,(BRAND/filename).read_bytes())
                    view._get_image_data.assert_not_called()


if __name__ == "__main__":
    unittest.main()
