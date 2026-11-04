"""Small account portraits without public media URLs or original image metadata."""
import base64
from io import BytesIO
import warnings

from django.contrib.auth import get_user_model
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import permissions
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView


class ProfilePhotoView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def post(self, request):
        upload = request.FILES.get("photo")
        if not upload or upload.size > 3 * 1024 * 1024:
            raise ValidationError({"photo": "Choose a JPEG, PNG, or WebP photo under 3 MB."})
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(upload) as source:
                    if source.format not in {"JPEG", "PNG", "WEBP"} or source.width * source.height > 16_000_000:
                        raise ValueError("Unsupported image")
                    portrait = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), (192, 192))
                    output = BytesIO()
                    portrait.save(output, format="JPEG", quality=80, optimize=True)
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            raise ValidationError({"photo": "Use a valid JPEG, PNG, or WebP photo up to 16 megapixels."}) from exc
        photo = "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")
        get_user_model().objects.filter(pk=request.user.pk).update(profile_photo=photo)
        request.user.profile_photo = photo
        return Response({"profile_photo": photo})

    def delete(self, request):
        get_user_model().objects.filter(pk=request.user.pk).update(profile_photo="")
        request.user.profile_photo = ""
        return Response({"profile_photo": ""})
