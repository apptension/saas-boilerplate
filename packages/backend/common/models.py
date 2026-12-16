from django.db import models
from django.core.files.base import ContentFile
from io import BytesIO
from common.graphql import exceptions as graphql_exceptions
from PIL import Image, ImageMath
from django.utils.translation import gettext as _


class ImageWithThumbnailMixin:
    FILE_FORMATS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "gif": "GIF", "webp": "WEBP"}
    # A small compressed file can decode to a huge image: a 1 MB PNG can hold over 150 megapixels
    MAX_IMAGE_PIXELS = 25_000_000

    def make_thumbnail(self):
        image = Image.open(self.original)
        # Image.open reads only the header, so the size is known before any pixel is decoded
        if image.width * image.height > self.MAX_IMAGE_PIXELS:
            raise graphql_exceptions.GraphQlValidationError(
                {self.ERROR_FIELD_NAME: [_("Image dimensions are too large.")]}
            )
        if image.mode.startswith("I"):
            # Pillow 13 opens 16-bit grayscale as I;16, which resize() rejects, and the output formats are 8-bit
            transparent_value = image.info.pop("transparency", None)
            alpha = None
            if transparent_value is not None:
                # The tRNS key is in the 16-bit range, so keep it as an alpha channel instead of rescaling it
                alpha = ImageMath.lambda_eval(
                    lambda args: (args["image"] != transparent_value) * 255, image=image.convert("I")
                ).convert("L")
            divisor = 256
            if image.mode == "I":
                # 32-bit grayscale has no fixed range: keep 8-bit values as they are and fit larger ones into 8 bits
                maximum = image.getextrema()[1]
                divisor = 1 if maximum <= 255 else 256 if maximum <= 65535 else maximum / 255
            elif image.mode != "I;16":
                # point() takes only I and I;16, so the big-endian and native 16-bit modes go through I
                image = image.convert("I")
            image = image.point(lambda value: value / divisor).convert("L")
            if alpha is not None:
                image.putalpha(alpha)
        image.thumbnail(self.THUMBNAIL_SIZE, Image.Resampling.LANCZOS)

        file_name = self.original.name.split("/")[-1]
        extension = self.original.name.split(".")[-1]
        file_format = self.FILE_FORMATS.get(extension.lower())
        if not file_format:
            raise graphql_exceptions.GraphQlValidationError(
                {self.ERROR_FIELD_NAME: [_("Unsupported image file format.")]}
            )

        temp_thumbnail = BytesIO()
        image.save(temp_thumbnail, file_format)
        temp_thumbnail.seek(0)

        self.thumbnail.save(file_name, ContentFile(temp_thumbnail.read()), save=False)
        temp_thumbnail.close()

    def save(self, *args, **kwargs):
        if self.original:
            self.make_thumbnail()
        super().save(*args, **kwargs)


class TimestampedMixin(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantDependentModelMixin(models.Model):
    """
    A mixin class for models that are dependent on a specific tenant.
    """

    tenant = models.ForeignKey(
        to="multitenancy.Tenant",
        on_delete=models.CASCADE,
        related_name="%(class)s_set",
        verbose_name="Tenant",
        blank=True,
        null=True,
    )

    class Meta:
        abstract = True
