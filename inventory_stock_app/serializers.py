from io import BytesIO
from uuid import uuid4

from django.db import transaction
from django.contrib.auth import password_validation, authenticate
from django.core.files.base import ContentFile
from django.utils import timezone

from PIL import Image, ImageOps

from rest_framework import serializers
from rest_framework.authtoken.models import Token

from .models import (
    Cart,
    CartItem,
    Order,
    OrderItem,
    Payment,
    Product,
    ProductCategory,
    Shop,
    StockMovement,
    User,
)


# ============================================================
# IMAGE COMPRESSION
# ============================================================

def compress_product_image(uploaded_file):
    """Resize and convert an uploaded product image to WebP."""
    try:
        image = Image.open(uploaded_file)
        image = ImageOps.exif_transpose(image)
    except Exception as exc:
        raise serializers.ValidationError(
            "Upload a valid image."
        ) from exc

    has_transparency = (
        image.mode in ("RGBA", "LA")
        or (image.mode == "P" and "transparency" in image.info)
    )

    image = image.convert(
        "RGBA" if has_transparency else "RGB"
    )
    image.thumbnail((1600, 1600))

    output = BytesIO()
    image.save(
        output,
        format="WEBP",
        quality=82,
        method=6,
    )

    return ContentFile(
        output.getvalue(),
        name=f"{uuid4().hex}.webp",
    )


# ============================================================
# CUSTOMER SERIALIZERS
# ============================================================

class UserRegistrationSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "password",
            "full_name",
            "phone",
            "address",
        )
        read_only_fields = ("id",)

    def validate_password(self, value):
        password_validation.validate_password(value)
        return value

    def create(self, validated_data):
        password = validated_data.pop("password")

        user = User(
            **validated_data,
            role=User.Role.CUSTOMER,
        )

        user.set_password(password)
        user.save()

        return user


class UserSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "full_name",
            "phone",
            "address",
            "role",
            "is_superuser",
            "admin_status",
            "admin_approved_by",
            "admin_approved_at",
            "admin_rejection_reason",
            "date_joined",
        )
        read_only_fields = fields


class UserLoginSerializer(serializers.Serializer):
    email = serializers.EmailField()

    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )

    def validate(self, attrs):
        email = attrs.get("email").strip()
        password = attrs.get("password")

        existing_user = User.objects.filter(
            email__iexact=email
        ).first()

        if existing_user is None:
            raise serializers.ValidationError(
                "Invalid email or password."
            )

        user = authenticate(
            request=self.context.get("request"),
            username=existing_user.get_username(),
            password=password,
        )

        if user is None:
            raise serializers.ValidationError(
                "Invalid email or password."
            )

        if not user.is_active:
            raise serializers.ValidationError(
                "This account is inactive."
            )

        if user.role != User.Role.CUSTOMER:
            raise serializers.ValidationError(
                "Please use the correct login page for this account."
            )

        token, created = Token.objects.get_or_create(
            user=user
        )

        attrs["user"] = user
        attrs["token"] = token.key

        return attrs


# ============================================================
# ADMIN SERIALIZERS
# ============================================================


class AdminLoginSerializer(serializers.Serializer):
    """Authenticate approved Admin and Superadmin accounts only."""

    email = serializers.EmailField()

    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )

    def validate(self, attrs):
        email = attrs["email"].strip()
        password = attrs["password"]

        existing_user = User.objects.filter(
            email__iexact=email,
            role=User.Role.ADMIN,
        ).first()

        if existing_user is None:
            raise serializers.ValidationError({
                "detail": "Invalid email or password."
            })

        user = authenticate(
            request=self.context.get("request"),
            username=existing_user.get_username(),
            password=password,
        )

        if user is None:
            raise serializers.ValidationError({
                "detail": "Invalid email or password."
            })

        if not user.is_active:
            raise serializers.ValidationError({
                "detail": "This account is inactive."
            })

        # Superadmin does not require approval.
        # Normal Admin must be approved by Superadmin.
        if (
            not user.is_superuser
            and user.admin_status != User.AdminStatus.APPROVED
        ):

            if user.admin_status == User.AdminStatus.PENDING:
                message = (
                    "Your Admin account is waiting "
                    "for Superadmin approval."
                )

            elif user.admin_status == User.AdminStatus.REJECTED:
                message = (
                    "Your Admin account application was rejected."
                )

            else:
                message = "This Admin account is not approved."

            raise serializers.ValidationError({
                "detail": message
            })

        if not user.is_staff:
            raise serializers.ValidationError({
                "detail": "This account does not have Admin access."
            })

        token, created = Token.objects.get_or_create(
            user=user
        )

        attrs["user"] = user
        attrs["token"] = token

        return attrs



class AdminRegistrationSerializer(serializers.Serializer):
    """Create a Normal Admin account requiring approval."""

    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()

    password = serializers.CharField(
        write_only=True,
        min_length=8,
        trim_whitespace=False,
        style={"input_type": "password"},
    )

    full_name = serializers.CharField(max_length=100)

    phone = serializers.CharField(
        max_length=12,
        required=False,
        allow_blank=True,
    )

    address = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
    )

    def validate_username(self, value):
        if User.objects.filter(
            username__iexact=value
        ).exists():
            raise serializers.ValidationError(
                "This username is already taken."
            )

        return value

    def validate_email(self, value):
        if User.objects.filter(
            email__iexact=value
        ).exists():
            raise serializers.ValidationError(
                "This email is already registered."
            )

        return value

    def validate_password(self, value):
        password_validation.validate_password(value)
        return value

    @transaction.atomic
    def create(self, validated_data):
        password = validated_data.pop("password")

        admin = User.objects.create_user(
            username=validated_data["username"],
            email=validated_data["email"],
            password=password,
            full_name=validated_data["full_name"],
            phone=validated_data.get("phone", ""),
            address=validated_data.get("address", ""),
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=False,
            admin_status=User.AdminStatus.PENDING,
            admin_approved_by=None,
            admin_approved_at=None,
            admin_rejection_reason="",
        )

        return admin


class AdminApprovalSerializer(serializers.Serializer):
    """Approve or reject a pending Admin application."""

    admin_status = serializers.ChoiceField(
        choices=(
            User.AdminStatus.APPROVED,
            User.AdminStatus.REJECTED,
        )
    )

    rejection_reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
    )

    def validate(self, attrs):
        admin = self.context.get("admin")

        if admin is None:
            raise serializers.ValidationError(
                "Admin account context is required."
            )

        if (
            admin.role != User.Role.ADMIN
            or admin.is_superuser
        ):
            raise serializers.ValidationError(
                "Only Normal Admin applications can be reviewed."
            )

        if admin.admin_status != User.AdminStatus.PENDING:
            raise serializers.ValidationError(
                "Only pending Admin applications can be reviewed."
            )

        if (
            attrs["admin_status"] == User.AdminStatus.REJECTED
            and not attrs.get("rejection_reason", "").strip()
        ):
            raise serializers.ValidationError({
                "rejection_reason": (
                    "Provide a reason for rejecting "
                    "this Admin application."
                )
            })

        return attrs

    def save(self, **kwargs):
        admin = self.context["admin"]

        request = self.context.get("request")
        reviewer = request.user if request else None

        admin.admin_status = self.validated_data["admin_status"]
        admin.admin_approved_by = reviewer
        admin.admin_approved_at = timezone.now()

        if admin.admin_status == User.AdminStatus.REJECTED:
            admin.admin_rejection_reason = self.validated_data[
                "rejection_reason"
            ].strip()
        else:
            admin.admin_rejection_reason = ""

        admin.save(update_fields=[
            "admin_status",
            "admin_approved_by",
            "admin_approved_at",
            "admin_rejection_reason",
        ])

        return admin


# ============================================================
# USER PROFILE SERIALIZER
# ============================================================

class ProfileSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "full_name",
            "phone",
            "address",
        )
        read_only_fields = (
            "id",
            "username",
            "email",
        )


# ============================================================
# SHOP SERIALIZERS
# ============================================================

class ShopSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    merchant = UserSerializer(read_only=True)
    approved_by = UserSerializer(read_only=True)

    class Meta:
        model = Shop
        fields = (
            "id",
            "merchant",
            "shop_name",
            "shop_description",
            "phone",
            "address",
            "wallet_phone",
            "status",
            "approved_by",
            "approved_at",
            "is_active",
            "created_at",
            "updated_at",
        )

        read_only_fields = (
            "id",
            "merchant",
            "status",
            "approved_by",
            "approved_at",
            "is_active",
            "created_at",
            "updated_at",
        )

    def create(self, validated_data):
        request = self.context.get("request")

        if request is None or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authentication is required."
            )

        if request.user.role != User.Role.MERCHANT:
            raise serializers.ValidationError(
                "Only merchants can create a shop."
            )

        if Shop.objects.filter(merchant=request.user).exists():
            raise serializers.ValidationError(
                "This merchant already has a shop."
            )

        return Shop.objects.create(
            merchant=request.user,
            **validated_data,
        )


class ShopModerationSerializer(serializers.ModelSerializer):
    """Use from an admin-protected view."""

    class Meta:
        model = Shop
        fields = (
            "status",
            "is_active",
            "approved_by",
            "approved_at",
        )
        read_only_fields = (
            "approved_by",
            "approved_at",
        )


# ============================================================
# PRODUCT CATEGORY SERIALIZER
# ============================================================

class ProductCategorySerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    class Meta:
        model = ProductCategory
        fields = (
            "id",
            "category_name",
            "description",
            "is_active",
            "created_at",
        )
        read_only_fields = (
            "id",
            "created_at",
        )


# ============================================================
# PRODUCT SERIALIZER
# ============================================================

class ProductSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    shop_name = serializers.CharField(
        source="shop.shop_name",
        read_only=True,
    )

    category_name = serializers.CharField(
        source="category.category_name",
        read_only=True,
    )

    available_quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        read_only=True,
    )

    class Meta:
        model = Product
        fields = (
            "id",
            "shop",
            "shop_name",
            "category",
            "category_name",
            "product_code",
            "product_name",
            "brand",
            "model",
            "description",
            "product_img",
            "unit",
            "price",
            "warranty_months",
            "stock_quantity",
            "reserved_quantity",
            "available_quantity",
            "low_stock_level",
            "is_active",
            "created_at",
            "updated_at",
        )

        read_only_fields = (
            "id",
            "shop",
            "reserved_quantity",
            "created_at",
            "updated_at",
        )

    def validate_product_img(self, uploaded_file):
        if uploaded_file:
            return compress_product_image(uploaded_file)

        return uploaded_file

    def validate_category(self, category):
        if not category.is_active:
            raise serializers.ValidationError(
                "This category is inactive."
            )

        return category

    def validate(self, attrs):
        stock = attrs.get(
            "stock_quantity",
            getattr(self.instance, "stock_quantity", None),
        )

        reserved = getattr(
            self.instance,
            "reserved_quantity",
            0,
        )

        if stock is not None and reserved > stock:
            raise serializers.ValidationError({
                "stock_quantity": (
                    "Stock cannot be less than reserved stock."
                )
            })

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")

        if request is None or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authentication is required."
            )

        if request.user.role != User.Role.MERCHANT:
            raise serializers.ValidationError(
                "Only merchants can create products."
            )

        try:
            shop = request.user.shop
        except Shop.DoesNotExist:
            raise serializers.ValidationError(
                "Create a shop profile before adding products."
            )

        if (
            shop.status != Shop.Status.APPROVED
            or not shop.is_active
        ):
            raise serializers.ValidationError(
                "The shop must be approved and active "
                "before listing products."
            )

        return Product.objects.create(
            shop=shop,
            **validated_data,
        )

    def update(self, instance, validated_data):
        request = self.context.get("request")

        if request is None or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authentication is required."
            )

        if (
            request.user.role != User.Role.MERCHANT
            or instance.shop.merchant_id != request.user.pk
        ):
            raise serializers.ValidationError(
                "You can only update products belonging to your shop."
            )

        return super().update(instance, validated_data)


# ============================================================
# CART ITEM SERIALIZER
# ============================================================

class CartItemSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    product_name = serializers.CharField(
        source="product.product_name",
        read_only=True,
    )

    product_code = serializers.CharField(
        source="product.product_code",
        read_only=True,
    )

    unit_price = serializers.DecimalField(
        source="product.price",
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )

    line_total = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = (
            "id",
            "cart",
            "product",
            "product_name",
            "product_code",
            "unit_price",
            "quantity",
            "line_total",
        )

        read_only_fields = (
            "id",
            "cart",
            "product_name",
            "product_code",
            "unit_price",
            "line_total",
        )

    def get_line_total(self, obj):
        return obj.product.price * obj.quantity

    def validate_product(self, product):
        if (
            not product.is_active
            or not product.shop.is_active
            or product.shop.status != Shop.Status.APPROVED
        ):
            raise serializers.ValidationError(
                "This product is not available."
            )

        return product

    def validate(self, attrs):
        product = attrs.get(
            "product",
            getattr(self.instance, "product", None),
        )

        quantity = attrs.get(
            "quantity",
            getattr(self.instance, "quantity", None),
        )

        cart = (
            self.context.get("cart")
            or getattr(self.instance, "cart", None)
        )

        if cart and product and cart.shop_id != product.shop_id:
            raise serializers.ValidationError({
                "product": (
                    "The product must belong to the cart's shop."
                )
            })

        if (
            product
            and quantity is not None
            and quantity > product.available_quantity
        ):
            raise serializers.ValidationError({
                "quantity": (
                    "Requested quantity exceeds available stock."
                )
            })

        return attrs


# ============================================================
# CART SERIALIZER
# ============================================================

class CartSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    shop_name = serializers.CharField(
        source="shop.shop_name",
        read_only=True,
    )

    items = CartItemSerializer(
        many=True,
        read_only=True,
    )

    item_count = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = (
            "id",
            "shop",
            "shop_name",
            "items",
            "item_count",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_item_count(self, obj):
        return obj.items.count()


# ============================================================
# CHECKOUT SERIALIZER
# ============================================================

class CheckoutSerializer(serializers.Serializer):
    """Input for checkout; delivery and pickup aren't backend fields."""

    cart = serializers.IntegerField(min_value=1)

    customer_note = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
    )


# ============================================================
# ORDER ITEM SERIALIZER
# ============================================================

class OrderItemSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    class Meta:
        model = OrderItem
        fields = (
            "id",
            "product",
            "product_code",
            "product_name",
            "unit",
            "unit_price",
            "quantity",
            "total_price",
        )
        read_only_fields = fields


# ============================================================
# PAYMENT SERIALIZER
# ============================================================

class PaymentSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    order_number = serializers.ReadOnlyField(
        source="order.order_number",
    )

    class Meta:
        model = Payment
        fields = (
            "id",
            "order",
            "order_number",
            "payment_status",
            "amount",
            "currency",
            "wallet_phone_snapshot",
            "transaction_last5",
            "verified_by",
            "submitted_at",
            "verified_at",
            "rejection_reason",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


# ============================================================
# ORDER SERIALIZER
# ============================================================

class OrderSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    order_number = serializers.ReadOnlyField()

    items = OrderItemSerializer(
        many=True,
        read_only=True,
    )

    payments = PaymentSerializer(
        many=True,
        read_only=True,
    )

    shop_name = serializers.CharField(
        source="shop.shop_name",
        read_only=True,
    )

    customer_name = serializers.CharField(
        source="customer.full_name",
        read_only=True,
    )

    class Meta:
        model = Order
        fields = (
            "id",
            "order_number",
            "customer",
            "customer_name",
            "shop",
            "shop_name",
            "order_status",
            "subtotal",
            "total_amount",
            "customer_note",
            "items",
            "payments",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


# ============================================================
# ORDER STATUS UPDATE SERIALIZER
# ============================================================

class OrderStatusUpdateSerializer(serializers.ModelSerializer):
    """Use from a merchant/admin-protected view with transition checks."""

    class Meta:
        model = Order
        fields = ("order_status",)


# ============================================================
# PAYMENT SUBMISSION SERIALIZER
# ============================================================

class PaymentSubmissionSerializer(serializers.ModelSerializer):
    """Customer submits the final five transaction digits."""

    transaction_last5 = serializers.RegexField(
        regex=r"^\d{5}$"
    )

    class Meta:
        model = Payment
        fields = ("transaction_last5",)

    def update(self, instance, validated_data):
        if instance.payment_status not in (
            Payment.Status.PENDING,
            Payment.Status.REJECTED,
        ):
            raise serializers.ValidationError(
                "This payment cannot be resubmitted."
            )

        instance.transaction_last5 = validated_data["transaction_last5"]
        instance.payment_status = Payment.Status.SUBMITTED
        instance.submitted_at = timezone.now()
        instance.rejection_reason = ""

        instance.save(update_fields=[
            "transaction_last5",
            "payment_status",
            "submitted_at",
            "rejection_reason",
            "updated_at",
        ])

        return instance


# ============================================================
# PAYMENT REVIEW SERIALIZER
# ============================================================

class PaymentReviewSerializer(serializers.Serializer):
    """Validate a merchant decision; the view/service must enforce ownership."""

    payment_status = serializers.ChoiceField(
        choices=(
            Payment.Status.VERIFIED,
            Payment.Status.REJECTED,
        )
    )

    rejection_reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
    )

    def validate(self, attrs):
        payment = self.context.get("payment")

        if payment is None:
            raise serializers.ValidationError(
                "Payment context is required."
            )

        if payment.payment_status != Payment.Status.SUBMITTED:
            raise serializers.ValidationError(
                "Only submitted payments can be reviewed."
            )

        if (
            attrs["payment_status"] == Payment.Status.REJECTED
            and not attrs.get("rejection_reason")
        ):
            raise serializers.ValidationError({
                "rejection_reason": (
                    "Provide a reason for rejecting payment."
                )
            })

        return attrs


# ============================================================
# STOCK MOVEMENT SERIALIZER
# ============================================================

class StockMovementSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(
        source="pk",
        read_only=True,
    )

    product_name = serializers.CharField(
        source="product.product_name",
        read_only=True,
    )

    created_by_name = serializers.CharField(
        source="created_by.full_name",
        read_only=True,
    )

    class Meta:
        model = StockMovement
        fields = (
            "id",
            "product",
            "product_name",
            "order_item",
            "created_by",
            "created_by_name",
            "movement_type",
            "quantity_change",
            "stock_before",
            "stock_after",
            "note",
            "created_at",
        )
        read_only_fields = fields


# ============================================================
# MERCHANT LOGIN SERIALIZER
# ============================================================

class MerchantLoginSerializer(serializers.Serializer):
    email = serializers.EmailField()

    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        email = attrs.get("email")
        password = attrs.get("password")

        existing_user = User.objects.filter(
            email__iexact=email
        ).first()

        if not existing_user:
            raise serializers.ValidationError({
                "detail": "Invalid email or password."
            })

        user = authenticate(
            request=self.context.get("request"),
            username=existing_user.get_username(),
            password=password,
        )

        if not user:
            raise serializers.ValidationError({
                "detail": "Invalid email or password."
            })

        if not user.is_active:
            raise serializers.ValidationError({
                "detail": "Your account is inactive."
            })

        if user.role != "merchant":
            raise serializers.ValidationError({
                "detail": "This account is not a merchant account."
            })

        try:
            shop = user.shop
        except User.shop.RelatedObjectDoesNotExist:
            raise serializers.ValidationError({
                "detail": "Merchant shop does not exist."
            })

        if not shop.is_active or shop.status == "suspended":
            raise serializers.ValidationError({
                "detail": (
                    "Your shop account is suspended or inactive."
                )
            })

        token, created = Token.objects.get_or_create(
            user=user
        )

        attrs["user"] = user
        attrs["shop"] = shop
        attrs["token"] = token

        return attrs


# ============================================================
# MERCHANT REGISTRATION SERIALIZER
# ============================================================

class MerchantRegistrationSerializer(serializers.Serializer):
    # User table fields

    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()

    password = serializers.CharField(
        write_only=True,
        min_length=8,
        trim_whitespace=False,
    )

    full_name = serializers.CharField(max_length=100)

    phone = serializers.CharField(
        max_length=12,
        required=False,
        allow_blank=True,
    )

    address = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
    )

    # Shop table fields

    shop_name = serializers.CharField(max_length=100)

    shop_description = serializers.CharField(
        required=False,
        allow_blank=True,
    )

    shop_phone = serializers.CharField(
        max_length=12,
        required=False,
        allow_blank=True,
    )

    shop_address = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
    )

    wallet_phone = serializers.CharField(max_length=12)

    def validate_username(self, value):
        if User.objects.filter(
            username__iexact=value
        ).exists():
            raise serializers.ValidationError(
                "This username is already taken."
            )

        return value

    def validate_email(self, value):
        if User.objects.filter(
            email__iexact=value
        ).exists():
            raise serializers.ValidationError(
                "This email is already registered."
            )

        return value

    @transaction.atomic
    def create(self, validated_data):
        password = validated_data.pop("password")

        # Create User record
        merchant = User.objects.create_user(
            username=validated_data["username"],
            email=validated_data["email"],
            password=password,
            full_name=validated_data["full_name"],
            phone=validated_data.get("phone", ""),
            address=validated_data.get("address", ""),
            role=User.Role.MERCHANT,
        )

        # Create Shop record linked to User
        shop = Shop.objects.create(
            merchant=merchant,
            shop_name=validated_data["shop_name"],
            shop_description=validated_data.get(
                "shop_description",
                "",
            ),
            phone=validated_data.get("shop_phone", ""),
            address=validated_data.get("shop_address", ""),
            wallet_phone=validated_data["wallet_phone"],
            status=Shop.Status.PENDING,
        )

        return {
            "merchant": merchant,
            "shop": shop,
        }


# ============================================================
# MERCHANT PROFILE SERIALIZER
# ============================================================

class MerchantProfileSerializer(serializers.Serializer):
    # User table fields

    user_id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)
    email = serializers.EmailField(read_only=True)

    full_name = serializers.CharField(
        max_length=100,
        required=False,
    )

    phone = serializers.CharField(
        max_length=12,
        required=False,
        allow_blank=True,
    )

    address = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
    )

    role = serializers.CharField(read_only=True)

    # Shop table fields

    shop_id = serializers.IntegerField(read_only=True)

    shop_name = serializers.CharField(
        max_length=100,
        required=False,
    )

    shop_description = serializers.CharField(
        required=False,
        allow_blank=True,
    )

    shop_phone = serializers.CharField(
        max_length=12,
        required=False,
        allow_blank=True,
    )

    shop_address = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
    )

    wallet_phone = serializers.CharField(
        max_length=12,
        required=False,
    )

    shop_status = serializers.CharField(read_only=True)

    def to_representation(self, instance):
        shop = instance.shop

        return {
            "user_id": instance.user_id,
            "username": instance.username,
            "email": instance.email,
            "full_name": instance.full_name,
            "phone": instance.phone,
            "address": instance.address,
            "role": instance.role,
            "shop_id": shop.shop_id,
            "shop_name": shop.shop_name,
            "shop_description": shop.shop_description,
            "shop_phone": shop.phone,
            "shop_address": shop.address,
            "wallet_phone": shop.wallet_phone,
            "shop_status": shop.status,
        }

    @transaction.atomic
    def update(self, instance, validated_data):
        # Update User table

        user_fields = [
            "full_name",
            "phone",
            "address",
        ]

        for field in user_fields:
            if field in validated_data:
                setattr(
                    instance,
                    field,
                    validated_data[field],
                )

        instance.save()

        # Update Shop table

        shop = instance.shop

        shop_fields = {
            "shop_name": "shop_name",
            "shop_description": "shop_description",
            "shop_phone": "phone",
            "shop_address": "address",
            "wallet_phone": "wallet_phone",
        }

        for request_field, model_field in shop_fields.items():
            if request_field in validated_data:
                setattr(
                    shop,
                    model_field,
                    validated_data[request_field],
                )

        shop.save()

        return instance