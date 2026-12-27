"""Private, content-addressed files. Never perform storage I/O inside checkout."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.http import FileResponse, Http404
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

MAX_IMAGE = 2 * 1024 * 1024
MAX_ASSET = 16 * 1024 * 1024
TYPES = {'webp': 'image/webp', 'png': 'image/png', 'jpg': 'image/jpeg',
         'glb': 'model/gltf-binary', 'gltf': 'model/gltf+json'}


def private_store():
    return FileSystemStorage(location=settings.ORDER_MEDIA_ROOT)


def store(data, extension):
    key = f'order-media/{sha256(data).hexdigest()}.{extension}'
    if getattr(settings, 'CLOUDINARY_CLOUD_NAME', None):
        from cloudinary import uploader
        result = uploader.upload(BytesIO(data), public_id=key, type='authenticated',
                                 resource_type='raw', overwrite=False, timeout=12)
        if result.get('public_id') != key:
            raise OSError('Media storage did not confirm the upload.')
    else:
        storage = private_store()
        if not storage.exists(key):
            name = storage.save(key, ContentFile(data))
            if name != key:
                storage.delete(name)
    return key


def preview(upload):
    if not upload:
        return ''
    if upload.size > MAX_IMAGE:
        raise ValidationError('The preview must be smaller than 2 MB.')
    output, extension = encode_preview(upload)
    try:
        return store(output.getvalue(), extension)
    except Exception as exc:
        raise ValidationError('Preview storage is unavailable. Please retry saving your design.') from exc


def preview_bytes(data):
    output, extension = encode_preview(BytesIO(data))
    output.seek(0)
    return output, TYPES[extension]


def encode_preview(upload):
    try:
        with Image.open(upload) as source:
            if source.format not in ('PNG', 'WEBP', 'JPEG') or max(source.size) > 4096:
                raise ValueError()
            if getattr(upload, 'content_type', None) not in (None, Image.MIME.get(source.format)):
                raise ValueError()
            if getattr(source, 'is_animated', False):
                raise ValueError()
            image = ImageOps.exif_transpose(source).convert('RGBA')
            image.thumbnail((512, 512), Image.Resampling.LANCZOS)
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise ValidationError('Upload a valid PNG, JPEG or WebP preview.')
    output = BytesIO()
    try:
        image.save(output, 'WEBP', quality=86, method=4)
        if output.tell() > 150 * 1024:
            output.seek(0)
            output.truncate()
            image.save(output, 'WEBP', quality=75)
        extension = 'webp'
    except (OSError, KeyError):
        output = BytesIO()
        image.save(output, 'PNG', optimize=True)
        extension = 'png'
    return output, extension


def archive(field, *, model=False):
    """Copy the actual file, not a mutable catalog URL. Missing files have an explicit fallback."""
    if not field:
        return ''
    try:
        with field.storage.open(field.name, 'rb') as source:
            data = source.read(MAX_ASSET + 1)
        if not data or len(data) > MAX_ASSET:
            return ''
        if model:
            extension = Path(field.name).suffix.lower().lstrip('.')
            if extension not in ('glb', 'gltf'):
                return ''
            import json
            if extension == 'glb':
                if not data.startswith(b'glTF') or data[16:20] != b'JSON':
                    return ''
                size = int.from_bytes(data[12:16], 'little')
                doc = json.loads(data[20:20 + size])
            else:
                doc = json.loads(data)
            if any(not entry.get('uri', 'data:').startswith('data:')
                   for entry in doc.get('images', []) + doc.get('buffers', [])):
                return ''
        else:
            with Image.open(BytesIO(data)) as image:
                extension = {'PNG': 'png', 'JPEG': 'jpg', 'WEBP': 'webp'}.get(image.format)
                if not extension:
                    return ''
                image.verify()
        return store(data, extension)
    except Exception:
        # A broken catalog file must never make an order appear to have an exact model.
        return ''


def media_response(key):
    if not re.fullmatch(r'order-media/[0-9a-f]{64}\.(?:jpg|png|webp|glb|gltf)', key or ''):
        raise Http404
    try:
        if getattr(settings, 'CLOUDINARY_CLOUD_NAME', None):
            from cloudinary.utils import cloudinary_url
            url, _ = cloudinary_url(key, resource_type='raw', type='authenticated',
                                    sign_url=True, secure=True)
            response = requests.get(url, timeout=(4, 12), allow_redirects=False)
            if response.status_code != 200:
                raise Http404
            source = BytesIO(response.content)
        else:
            source = private_store().open(key, 'rb')
    except (OSError, requests.RequestException):
        raise Http404
    response = FileResponse(source, content_type=TYPES[key.rsplit('.', 1)[1]])
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
