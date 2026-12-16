from django.contrib.auth import password_validation
from rest_framework import serializers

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


class UserRegistrationSerializer(serializers.ModelSerializer):
    """Public registration creates a customer account."""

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
        user = User(**validated_data, role=User.Role.CUSTOMER)
        user.set_password(password)
        user.save()
        return user


class UserSerializer(serializers.ModelSerializer):
    """Safe user details; excludes password and privilege flags."""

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
            "date_joined",
        )
        read_only_fields = fields


class ProfileSerializer(serializers.ModelSerializer):
    """Self-service profile updates. Users cannot change their role here."""

    class Meta:
        model = User
        fields = ("id", "username", "email", "full_name", "phone", "address")
        read_only_fields = ("id", "username", "email")


class ShopSerializer(serializers.ModelSerializer):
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
            raise serializers.ValidationError("Authentication is required.")

        if request.user.role != User.Role.MERCHANT:
            raise serializers.ValidationError("Only merchants can create a shop.")

        return Shop.objects.create(merchant=request.user, **validated_data)


class ShopModerationSerializer(serializers.ModelSerializer):
    """Use only in an admin-protected view."""

    class Meta:
        model = Shop
        fields = ("status", "approved_by", "approved_at", "is_active")


class ProductCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCategory
        fields = ("id", "category_name", "description", "is_active", "created_at")
        read_only_fields = ("id", "created_at")


class ProductSerializer(serializers.ModelSerializer):
    shop_name = serializers.CharField(source="shop.shop_name", read_only=True)
    category_name = serializers.CharField(
        source="category.category_name",
        read_only=True,
    )
    available_quantity = serializers.IntegerField(read_only=True)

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

    def validate_category(self, category):
        if not category.is_active:
            raise serializers.ValidationError("This category is inactive.")
        return category

    def validate(self, attrs):
        stock = attrs.get(
            "stock_quantity",
            getattr(self.instance, "stock_quantity", None),
        )
        reserved = getattr(self.instance, "reserved_quantity", 0)

        if stock is not None and reserved > stock:
            raise serializers.ValidationError(
                {"stock_quantity": "Stock cannot be less than reserved stock."}
            )

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")

        if request is None or not request.user.is_authenticated:
            raise serializers.ValidationError("Authentication is required.")

        if request.user.role != User.Role.MERCHANT:
            raise serializers.ValidationError("Only merchants can create products.")

        try:
            shop = request.user.shop
        except Shop.DoesNotExist:
            raise serializers.ValidationError(
                "Create a shop profile before adding products."
            )

        if shop.status != Shop.Status.APPROVED or not shop.is_active:
            raise serializers.ValidationError(
                "The shop must be approved and active before listing products."
            )

        return Product.objects.create(shop=shop, **validated_data)


class CartItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(
        source="product.product_name",
        read_only=True,
    )
    product_code = serializers.CharField(
        source="product.product_code",
        read_only=True,
    )
    unit_price = serializers.IntegerField(
        source="product.price",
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
            raise serializers.ValidationError("This product is not available.")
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
        cart = attrs.get("cart", getattr(self.instance, "cart", None))

        if cart and product and cart.shop_id != product.shop_id:
            raise serializers.ValidationError(
                {"product": "The product must belong to the cart's shop."}
            )

        if (
            product
            and quantity is not None
            and quantity > product.available_quantity
        ):
            raise serializers.ValidationError(
                {"quantity": "Requested quantity exceeds available stock."}
            )

        return attrs


class CartSerializer(serializers.ModelSerializer):
    shop_name = serializers.CharField(source="shop.shop_name", read_only=True)
    items = CartItemSerializer(many=True, read_only=True)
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
        return sum(item.quantity for item in obj.items.all())


class OrderItemSerializer(serializers.ModelSerializer):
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


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    shop_name = serializers.CharField(source="shop.shop_name", read_only=True)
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
            "payment_status",
            "fulfillment_method",
            "total_amount",
            "customer_note",
            "items",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class OrderStatusUpdateSerializer(serializers.ModelSerializer):
    """Use in a merchant/admin-protected view with status transition checks."""

    class Meta:
        model = Order
        fields = ("order_status",)


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = (
            "id",
            "order",
            "payment_method",
            "amount",
            "transaction_ref",
            "payment_status",
            "verified_by",
            "verified_at",
            "reason",
            "created_at",
        )
        read_only_fields = fields


class PaymentVerificationSerializer(serializers.ModelSerializer):
    """Use only in a protected admin or payment-provider callback view."""

    class Meta:
        model = Payment
        fields = (
            "payment_status",
            "transaction_ref",
            "verified_at",
            "reason",
        )


class StockMovementSerializer(serializers.ModelSerializer):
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