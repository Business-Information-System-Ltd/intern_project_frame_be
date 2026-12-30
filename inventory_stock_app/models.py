
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class ProjectUserManager(UserManager):
    """Custom manager for project users."""

    def create_superuser(self, *args, **kwargs):
        kwargs["role"] = "admin"
        kwargs["is_staff"] = True
        kwargs["is_superuser"] = True
        kwargs["admin_status"] = "approved"

        return super().create_superuser(*args, **kwargs)


class User(AbstractUser):

    class Role(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        MERCHANT = "merchant", "Merchant"
        ADMIN = "admin", "Admin"

    class AdminStatus(models.TextChoices):
        NOT_REQUIRED = "not_required", "Not Required"
        PENDING = "pending", "Pending Approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user_id = models.BigAutoField(primary_key=True)

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=12, blank=True)
    address = models.CharField(max_length=255, blank=True)

    role = models.CharField(
        max_length=10,
        choices=Role.choices,
        default=Role.CUSTOMER,
    )

    # Admin approval information
    admin_status = models.CharField(
        max_length=20,
        choices=AdminStatus.choices,
        default=AdminStatus.NOT_REQUIRED,
    )

    admin_approved_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_admin_accounts",
    )

    admin_approved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    admin_rejection_reason = models.CharField(
        max_length=255,
        blank=True,
    )

    REQUIRED_FIELDS = ["email", "full_name"]

    objects = ProjectUserManager()

    def __str__(self):
        return self.full_name or self.username

    @property
    def is_admin_approved(self):
        """Check whether an admin account is allowed to access the system."""
        return (
            self.role == self.Role.ADMIN
            and self.admin_status == self.AdminStatus.APPROVED
        )

    @property
    def is_superadmin(self):
        """Identify Superadmin accounts."""
        return self.role == self.Role.ADMIN and self.is_superuser


class Shop(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        SUSPENDED = "suspended", "Suspended"

    shop_id = models.BigAutoField(primary_key=True)

    merchant = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="shop",
    )

    shop_name = models.CharField(max_length=100)
    shop_description = models.TextField(blank=True)
    phone = models.CharField(max_length=12, blank=True)
    address = models.CharField(max_length=255, blank=True)
    wallet_phone = models.CharField(max_length=12)

    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_shops",
    )

    approved_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.shop_name


class ProductCategory(models.Model):

    category_id = models.BigAutoField(primary_key=True)
    category_name = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.category_name


class Product(models.Model):

    class Unit(models.TextChoices):
        PIECE = "piece", "Piece"
        BAG = "bag", "Bag"
        KG = "kg", "Kilogram"
        METER = "meter", "Meter"
        CUBIC_FOOT = "cubic_foot", "Cubic foot"

    product_id = models.BigAutoField(primary_key=True)

    shop = models.ForeignKey(
        Shop,
        on_delete=models.PROTECT,
        related_name="products",
    )

    category = models.ForeignKey(
        ProductCategory,
        on_delete=models.PROTECT,
        related_name="products",
    )

    product_code = models.CharField(max_length=30)
    product_name = models.CharField(max_length=120)
    brand = models.CharField(max_length=60, blank=True)
    model = models.CharField(max_length=60, blank=True)
    description = models.TextField(blank=True)
    product_img = models.ImageField(upload_to="products/", blank=True)

    unit = models.CharField(
        max_length=20,
        choices=Unit.choices,
        default=Unit.PIECE,
    )

    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    stock_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )

    reserved_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )

    low_stock_level = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )

    warranty_months = models.PositiveSmallIntegerField(default=0)

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["shop", "product_code"],
                name="unique_product_code_shop",
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0),
                name="product_price_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(stock_quantity__gte=0),
                name="product_stock_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(reserved_quantity__gte=0),
                name="product_reserved_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(reserved_quantity__lte=F("stock_quantity")),
                name="product_reserved_lte_stock",
            ),
        ]

        indexes = [
            models.Index(
                fields=["category", "is_active"],
                name="product_category_active_idx",
            ),
            models.Index(
                fields=["shop", "is_active"],
                name="product_shop_active_idx",
            ),
        ]

    @property
    def available_quantity(self):
        return self.stock_quantity - self.reserved_quantity

    def __str__(self):
        return self.product_name


class Cart(models.Model):

    cart_id = models.BigAutoField(primary_key=True)

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="carts",
    )

    shop = models.ForeignKey(
        Shop,
        on_delete=models.PROTECT,
        related_name="carts",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["customer", "shop"],
                name="one_cart_per_customer_shop",
            ),
        ]


class CartItem(models.Model):

    cart_item_id = models.BigAutoField(primary_key=True)

    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        related_name="items",
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="cart_items",
    )

    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["cart", "product"],
                name="one_product_per_cart",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="cart_item_quantity_positive",
            ),
        ]


class Order(models.Model):

    class Status(models.TextChoices):
        PENDING_PAYMENT = "pending_payment", "Pending payment"
        PAYMENT_REVIEW = "payment_review", "Payment under review"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    order_id = models.BigAutoField(primary_key=True)

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
    )

    shop = models.ForeignKey(
        Shop,
        on_delete=models.PROTECT,
        related_name="orders",
    )

    order_status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_PAYMENT,
    )

    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    customer_note = models.CharField(max_length=255, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def order_number(self):
        if self.order_id is None:
            return None
        return f"{self.order_id:06d}"

    class Meta:
        indexes = [
            models.Index(
                fields=["customer", "-created_at"],
                name="order_customer_date_idx",
            ),
            models.Index(
                fields=["shop", "order_status", "-created_at"],
                name="order_shop_status_date_idx",
            ),
        ]

    def __str__(self):
        return self.order_number or "Unsaved order"


class OrderItem(models.Model):

    order_item_id = models.BigAutoField(primary_key=True)

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
    )

    product = models.ForeignKey(
        Product,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="order_items",
    )

    product_code = models.CharField(max_length=30)
    product_name = models.CharField(max_length=120)
    unit = models.CharField(max_length=20)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    total_price = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["order", "product"],
                name="one_product_per_order",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="order_item_quantity_positive",
            ),
        ]


class Payment(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting payment"
        SUBMITTED = "submitted", "Awaiting merchant verification"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    payment_id = models.BigAutoField(primary_key=True)

    order = models.ForeignKey(
        Order,
        on_delete=models.PROTECT,
        related_name="payments",
    )

    payment_status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )

    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="MMK")

    wallet_phone_snapshot = models.CharField(max_length=20)

    transaction_last5 = models.CharField(
        max_length=5,
        blank=True,
        validators=[
            RegexValidator(
                r"^\d{5}$",
                "Enter exactly five digits.",
            )
        ],
    )

    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="verified_payments",
    )

    submitted_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=255, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["order", "payment_status"],
                name="payment_order_status_idx",
            ),
        ]


class StockMovement(models.Model):

    class MovementType(models.TextChoices):
        RESTOCK = "restock", "Restock"
        SALE = "sale", "Sale"
        ADJUSTMENT = "adjustment", "Adjustment"
        RETURN = "return", "Return"
        RESERVATION = "reservation", "Reservation"
        RELEASE = "release", "Reservation release"

    stock_movement_id = models.BigAutoField(primary_key=True)

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )

    order_item = models.ForeignKey(
        OrderItem,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stock_movements",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stock_movements",
    )

    movement_type = models.CharField(
        max_length=15,
        choices=MovementType.choices,
    )

    quantity_change = models.DecimalField(max_digits=12, decimal_places=3)
    stock_before = models.DecimalField(max_digits=12, decimal_places=3)
    stock_after = models.DecimalField(max_digits=12, decimal_places=3)

    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["product", "-created_at"],
                name="stock_product_date_idx",
            ),
        ]
