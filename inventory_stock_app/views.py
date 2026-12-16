from django.shortcuts import render

# Create your views here.


import secrets
import string

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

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
from .serializers import (
    CartItemSerializer,
    CartSerializer,
    OrderItemSerializer,
    OrderSerializer,
    OrderStatusUpdateSerializer,
    PaymentSerializer,
    PaymentVerificationSerializer,
    ProductCategorySerializer,
    ProductSerializer,
    ProfileSerializer,
    ShopModerationSerializer,
    ShopSerializer,
    StockMovementSerializer,
    UserRegistrationSerializer,
    UserSerializer,
)


class IsAdminRole(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role == User.Role.ADMIN)


class IsMerchantRole(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role == User.Role.MERCHANT)


class UserViewSet(viewsets.GenericViewSet):
    queryset = User.objects.all()

    def get_permissions(self):
        if self.action == "register":
            return [permissions.AllowAny()]
        if self.action in ("list", "retrieve", "destroy"):
            return [IsAdminRole()]
        return [permissions.IsAuthenticated()]

    def get_serializer_class(self):
        if self.action == "register":
            return UserRegistrationSerializer
        if self.action == "me" or self.action == "update_me":
            return ProfileSerializer
        return UserSerializer

    def get_queryset(self):
        user = self.request.user
        if user.is_authenticated and user.role == User.Role.ADMIN:
            return User.objects.all()
        return User.objects.filter(pk=user.pk) if user.is_authenticated else User.objects.none()

    @action(detail=False, methods=["post"], permission_classes=[permissions.AllowAny])
    def register(self, request):
        serializer = UserRegistrationSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"], permission_classes=[permissions.IsAuthenticated])
    def me(self, request):
        return Response(ProfileSerializer(request.user).data)

    @action(detail=False, methods=["patch"], permission_classes=[permissions.IsAuthenticated], url_path="update-me")
    def update_me(self, request):
        serializer = ProfileSerializer(request.user, data=request.data, partial=True,
                                       context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def list(self, request):
        return Response(UserSerializer(self.get_queryset(), many=True).data)

    def retrieve(self, request, pk=None):
        user = self.get_object()
        return Response(UserSerializer(user).data)

    def destroy(self, request, pk=None):
        user = self.get_object()
        user.is_active = False
        user.save(update_fields=["is_active"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class ShopViewSet(viewsets.ModelViewSet):
    queryset = Shop.objects.select_related("merchant", "approved_by")
    serializer_class = ShopSerializer

    def get_permissions(self):
        if self.action == "create":
            return [IsMerchantRole()]
        if self.action in ("moderate", "destroy"):
            return [IsAdminRole()]
        if self.action in ("update", "partial_update"):
            return [permissions.IsAuthenticated()]
        return [permissions.AllowAny()]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.is_authenticated and user.role == User.Role.ADMIN:
            return qs
        if user.is_authenticated and user.role == User.Role.MERCHANT:
            return qs.filter(merchant=user)
        return qs.filter(status=Shop.Status.APPROVED, is_active=True)

    def perform_update(self, serializer):
        shop = self.get_object()
        if self.request.user.role != User.Role.ADMIN and shop.merchant_id != self.request.user.id:
            raise PermissionDenied("You can only edit your own shop.")
        serializer.save()

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])

    @action(detail=True, methods=["patch"], permission_classes=[IsAdminRole])
    def moderate(self, request, pk=None):
        shop = self.get_object()
        serializer = ShopModerationSerializer(shop, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        update = dict(serializer.validated_data)
        if update.get("status") == Shop.Status.APPROVED:
            update["approved_by"] = request.user
            update["approved_at"] = timezone.now()
        serializer.save(**update)
        return Response(ShopSerializer(shop, context=self.get_serializer_context()).data)


class ProductCategoryViewSet(viewsets.ModelViewSet):
    queryset = ProductCategory.objects.all()
    serializer_class = ProductCategorySerializer

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [IsAdminRole()]
        return [permissions.AllowAny()]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.user.is_authenticated and self.request.user.role == User.Role.ADMIN:
            return qs
        return qs.filter(is_active=True)

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])


class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.select_related("shop", "category")
    serializer_class = ProductSerializer

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [IsMerchantRole()]
        return [permissions.AllowAny()]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.is_authenticated and user.role == User.Role.ADMIN:
            return qs
        if user.is_authenticated and user.role == User.Role.MERCHANT:
            return qs.filter(shop__merchant=user)
        return qs.filter(is_active=True, shop__is_active=True, shop__status=Shop.Status.APPROVED,
                         category__is_active=True)

    def perform_update(self, serializer):
        product = self.get_object()
        if product.shop.merchant_id != self.request.user.id:
            raise PermissionDenied("You can only edit products from your shop.")
        serializer.save()

    def perform_destroy(self, instance):
        if instance.shop.merchant_id != self.request.user.id:
            raise PermissionDenied("You can only remove products from your shop.")
        instance.is_active = False
        instance.save(update_fields=["is_active"])


class CartViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CartSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if self.request.user.role != User.Role.CUSTOMER:
            return Cart.objects.none()
        return Cart.objects.filter(customer=self.request.user).select_related("shop").prefetch_related("items__product")

    @action(detail=False, methods=["post"])
    def get_or_create(self, request):
        if request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied("Only customers can use a cart.")
        shop_id = request.data.get("shop")
        if not shop_id:
            raise ValidationError({"shop": "This field is required."})
        try:
            shop = Shop.objects.get(pk=shop_id, status=Shop.Status.APPROVED, is_active=True)
        except Shop.DoesNotExist:
            raise ValidationError({"shop": "Shop not found or unavailable."})
        cart, _ = Cart.objects.get_or_create(customer=request.user, shop=shop)
        return Response(CartSerializer(cart, context=self.get_serializer_context()).data,
                        status=status.HTTP_200_OK)

    @action(detail=True, methods=["delete"])
    def clear(self, request, pk=None):
        cart = self.get_object()
        cart.items.all().delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CartItemViewSet(viewsets.ModelViewSet):
    serializer_class = CartItemSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        if self.request.user.role != User.Role.CUSTOMER:
            return CartItem.objects.none()
        return CartItem.objects.filter(cart__customer=self.request.user).select_related("product", "cart")

    def perform_create(self, serializer):
        if self.request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied("Only customers can add cart items.")
        product = serializer.validated_data["product"]
        cart, _ = Cart.objects.get_or_create(customer=self.request.user, shop=product.shop)
        item, created = CartItem.objects.get_or_create(
            cart=cart, product=product, defaults={"quantity": serializer.validated_data["quantity"]}
        )
        if not created:
            new_quantity = item.quantity + serializer.validated_data["quantity"]
            if new_quantity > product.available_quantity:
                raise ValidationError({"quantity": "Requested quantity exceeds available stock."})
            item.quantity = new_quantity
            item.save(update_fields=["quantity"])
        self._created_or_updated_item = item

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        output = self.get_serializer(self._created_or_updated_item)
        return Response(output.data, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        item = self.get_object()
        if item.cart.customer_id != self.request.user.id:
            raise PermissionDenied()
        serializer.save(cart=item.cart)


class CheckoutSerializer(serializers.Serializer):
    payment_method = serializers.ChoiceField(choices=Payment.Method.choices)
    fulfillment_method = serializers.ChoiceField(choices=Order.Fulfillment.choices)
    customer_note = serializers.CharField(required=False, allow_blank=True, max_length=100)


def _new_order_number():
    alphabet = string.ascii_uppercase + string.digits
    for _ in range(20):
        candidate = "".join(secrets.choice(alphabet) for _ in range(7))
        if not Order.objects.filter(order_number=candidate).exists():
            return candidate
    raise ValidationError("Could not generate a unique order number. Please retry.")


class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = Order.objects.select_related("customer", "shop").prefetch_related("items")
        if user.role == User.Role.ADMIN:
            return qs
        if user.role == User.Role.MERCHANT:
            return qs.filter(shop__merchant=user)
        return qs.filter(customer=user)

    @action(detail=False, methods=["post"], url_path="checkout")
    def checkout(self, request):
        if request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied("Only customers can check out.")
        input_serializer = CheckoutSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        cart_id = request.data.get("cart")
        if not cart_id:
            raise ValidationError({"cart": "Cart id is required."})

        with transaction.atomic():
            try:
                cart = Cart.objects.select_for_update().get(pk=cart_id, customer=request.user)
            except Cart.DoesNotExist:
                raise ValidationError({"cart": "Cart not found."})
            cart_items = list(cart.items.select_related("product", "product__shop").all())
            if not cart_items:
                raise ValidationError({"cart": "Cannot check out an empty cart."})

            locked_products = {
                product.pk: product
                for product in Product.objects.select_for_update().filter(
                    pk__in=[item.product_id for item in cart_items]
                )
            }
            total = 0
            for item in cart_items:
                product = locked_products[item.product_id]
                if (not product.is_active or product.shop_id != cart.shop_id
                        or product.shop.status != Shop.Status.APPROVED or not product.shop.is_active):
                    raise ValidationError({"cart": f"Product {product.product_name} is unavailable."})
                if item.quantity > product.available_quantity:
                    raise ValidationError({"cart": f"Insufficient stock for {product.product_name}."})
                total += product.price * item.quantity

            data = input_serializer.validated_data
            order = Order.objects.create(
                order_number=_new_order_number(), customer=request.user, shop=cart.shop,
                order_status=Order.Status.PENDING, payment_status="pending",
                fulfillment_method=data["fulfillment_method"], total_amount=total,
                customer_note=data.get("customer_note", ""),
            )
            for item in cart_items:
                product = locked_products[item.product_id]
                line_total = product.price * item.quantity
                order_item = OrderItem.objects.create(
                    order=order, product=product, product_code=product.product_code,
                    product_name=product.product_name, unit="piece", unit_price=product.price,
                    quantity=item.quantity, total_price=line_total,
                )
                before = product.stock_quantity
                product.reserved_quantity = F("reserved_quantity") + item.quantity
                product.save(update_fields=["reserved_quantity"])
                product.refresh_from_db(fields=["reserved_quantity"])
                StockMovement.objects.create(
                    product=product, order_item=order_item, created_by=request.user,
                    movement_type=StockMovement.MovementType.RESERVATION,
                    quantity_change=item.quantity, stock_before=before, stock_after=before,
                    note=f"Reserved for {order.order_number}",
                )
            Payment.objects.create(
                order=order, payment_method=data["payment_method"], amount=total,
                payment_status=Payment.Status.PENDING,
            )
            cart.items.all().delete()

        return Response(OrderSerializer(order, context=self.get_serializer_context()).data,
                        status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["patch"], url_path="status")
    def update_status(self, request, pk=None):
        order = self.get_object()
        user = request.user
        if user.role not in (User.Role.ADMIN, User.Role.MERCHANT):
            raise PermissionDenied("Only the merchant or an admin can update order status.")
        if user.role == User.Role.MERCHANT and order.shop.merchant_id != user.id:
            raise PermissionDenied()
        serializer = OrderStatusUpdateSerializer(order, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data.get("order_status")
        if new_status not in (Order.Status.APPROVED, Order.Status.CANCELLED):
            raise ValidationError({"order_status": "This endpoint supports approved or cancelled."})
        if order.order_status != Order.Status.PENDING:
            raise ValidationError({"order_status": "Only pending orders can be changed here."})

        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=order.pk)
            order.order_status = new_status
            order.save(update_fields=["order_status", "updated_at"])
            if new_status == Order.Status.CANCELLED:
                for item in order.items.select_related("product").all():
                    product = Product.objects.select_for_update().get(pk=item.product_id)
                    before = product.stock_quantity
                    product.reserved_quantity = max(0, product.reserved_quantity - item.quantity)
                    product.save(update_fields=["reserved_quantity"])
                    StockMovement.objects.create(
                        product=product, order_item=item, created_by=user,
                        movement_type=StockMovement.MovementType.RELEASE,
                        quantity_change=-item.quantity, stock_before=before, stock_after=before,
                        note=f"Released {order.order_number}",
                    )
        return Response(OrderSerializer(order, context=self.get_serializer_context()).data)


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = Payment.objects.select_related("order", "verified_by", "order__shop", "order__customer")
        user = self.request.user
        if user.role == User.Role.ADMIN:
            return qs
        if user.role == User.Role.MERCHANT:
            return qs.filter(order__shop__merchant=user)
        return qs.filter(order__customer=user)

    @action(detail=True, methods=["patch"], permission_classes=[IsAdminRole])
    def verify(self, request, pk=None):
        payment = self.get_object()
        serializer = PaymentVerificationSerializer(payment, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(verified_by=request.user, verified_at=timezone.now())
        payment.order.payment_status = payment.payment_status
        payment.order.save(update_fields=["payment_status", "updated_at"])
        return Response(PaymentSerializer(payment).data)


class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockMovementSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = StockMovement.objects.select_related("product", "created_by", "order_item")
        user = self.request.user
        if user.role == User.Role.ADMIN:
            return qs
        if user.role == User.Role.MERCHANT:
            return qs.filter(product__shop__merchant=user)
        return qs.none()


class OrderItemViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderItemSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user

        qs = OrderItem.objects.select_related(
            "order",
            "product",
            "order__shop",
            "order__customer",
        )

        if user.role == User.Role.ADMIN:
            return qs

        if user.role == User.Role.MERCHANT:
            return qs.filter(order__shop__merchant=user)

        return qs.filter(order__customer=user)
