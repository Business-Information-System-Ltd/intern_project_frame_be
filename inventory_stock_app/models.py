from django.db import models
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        MERCHANT = "merchant", "Merchant"
        ADMIN = "admin", "Admin"

    # AbstractUser already provides username, email, password, is_active and dates.
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=25)
    phone = models.CharField(max_length=12, blank=True)
    address = models.CharField(max_length=50, blank=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.CUSTOMER)

    def __str__(self):
        return self.full_name or self.username


class Shop(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        SUSPENDED = "suspended", "Suspended"

    merchant = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="shop")
    shop_name = models.CharField(max_length=50)
    shop_description = models.TextField(blank=True)
    phone = models.CharField(max_length=12, blank=True)
    address = models.CharField(max_length=50, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="approved_shops")
    approved_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.shop_name


class ProductCategory(models.Model):
    category_name = models.CharField(max_length=50, unique=True)
    description = models.CharField(max_length=50, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.category_name


class Product(models.Model):
    shop = models.ForeignKey(Shop, on_delete=models.PROTECT, related_name="products")
    category = models.ForeignKey(ProductCategory, on_delete=models.PROTECT, related_name="products")
    product_code = models.CharField(max_length=7, unique=True)
    product_name = models.CharField(max_length=50)
    brand = models.CharField(max_length=20, blank=True)
    model = models.CharField(max_length=20, blank=True)
    description = models.TextField(blank=True)
    # Upload handling/storage is configured separately (MEDIA_ROOT / object storage).
    product_img = models.ImageField(upload_to="products/", blank=True)
    price = models.IntegerField(validators=[MinValueValidator(0)])
    warranty_months = models.PositiveSmallIntegerField(default=0)
    stock_quantity = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    reserved_quantity = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    low_stock_level = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["category", "is_active"]), models.Index(fields=["shop", "is_active"])]
        constraints = [models.CheckConstraint(condition=models.Q(reserved_quantity__lte=models.F("stock_quantity")),
                                               name="product_reserved_lte_stock")]

    @property
    def available_quantity(self):
        return self.stock_quantity - self.reserved_quantity

    def __str__(self):
        return self.product_name


class Cart(models.Model):
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="carts")
    shop = models.ForeignKey(Shop, on_delete=models.PROTECT, related_name="carts")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "shop"], name="one_cart_per_customer_shop")]


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="cart_items")
    quantity = models.IntegerField(validators=[MinValueValidator(1)])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["cart", "product"], name="one_product_per_cart")]


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        CANCELLED = "cancelled", "Cancelled"
        
    class Fulfillment(models.TextChoices):
        DELIVERY = "delivery", "Delivery"
        PICKUP = "pickup", "Pickup"

    order_number = models.CharField(max_length=7, unique=True)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    shop = models.ForeignKey(Shop, on_delete=models.PROTECT, related_name="orders")
    order_status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    payment_status = models.CharField(max_length=20, choices=[("pending", "Pending"), ("paid", "Paid"),
                                    ("failed", "Failed"), ("refunded", "Refunded")], default="pending")
    fulfillment_method = models.CharField(max_length=10, choices=Fulfillment.choices, default=Fulfillment.DELIVERY)
    total_amount = models.IntegerField(validators=[MinValueValidator(0)])
    customer_note = models.CharField(max_length=100, blank=True)
    # Snapshot so an address edit later cannot rewrite an existing order's destination.
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.order_number


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="order_items")
    product_code = models.CharField(max_length=7)
    product_name = models.CharField(max_length=50)
    unit = models.CharField(max_length=30, default=1)
    unit_price = models.IntegerField(validators=[MinValueValidator(0)])
    quantity = models.IntegerField(validators=[MinValueValidator(1)])
    total_price = models.IntegerField(validators=[MinValueValidator(0)])


class StockMovement(models.Model):
    class MovementType(models.TextChoices):
        RESTOCK = "restock", "Restock"
        SALE = "sale", "Sale"
        ADJUSTMENT = "adjustment", "Adjustment"
        RETURN = "return", "Return"
        RESERVATION = "reservation", "Reservation"
        RELEASE = "release", "Reservation release"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock_movements")
    order_item = models.ForeignKey(OrderItem, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="stock_movements")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="stock_movements")
    movement_type = models.CharField(max_length=15, choices=MovementType.choices)
    quantity_change = models.IntegerField()
    stock_before = models.IntegerField()
    stock_after = models.IntegerField()
    note = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Payment(models.Model):
    class Method(models.TextChoices):
        COD = "cod", "Cash on delivery"
        WALLET = "wallet", "Wallet"
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="payments")
    payment_method = models.CharField(max_length=10, choices=Method.choices)
    amount = models.IntegerField(validators=[MinValueValidator(0)])
    transaction_ref = models.CharField(max_length=25, blank=True, db_index=True)
    payment_status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="verified_payments")
    verified_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["order", "payment_status"])]