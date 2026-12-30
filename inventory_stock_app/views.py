
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from rest_framework import permissions, status, viewsets, mixins
from rest_framework.authentication import TokenAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .permissions_config import get_user_permissions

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
    AdminLoginSerializer,
    AdminRegistrationSerializer,
    AdminApprovalSerializer,
    CartItemSerializer,
    CartSerializer,
    CheckoutSerializer,
    MerchantLoginSerializer,
    MerchantProfileSerializer,
    MerchantRegistrationSerializer,
    OrderItemSerializer,
    OrderSerializer,
    OrderStatusUpdateSerializer,
    PaymentReviewSerializer,
    PaymentSerializer,
    PaymentSubmissionSerializer,
    ProductCategorySerializer,
    ProductSerializer,
    ProfileSerializer,
    ShopModerationSerializer,
    ShopSerializer,
    StockMovementSerializer,
    UserRegistrationSerializer,
    UserLoginSerializer,
    UserSerializer,
)


# ============================================================
# PERMISSIONS
# ============================================================


class IsApprovedAdmin(permissions.BasePermission):
    """
    Allows approved normal Admins and Superadmins.
    """

    def has_permission(self, request, view):
        user = request.user

        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role == User.Role.ADMIN
            and user.is_staff
            and (
                user.is_superuser
                or user.admin_status == User.AdminStatus.APPROVED
            )
        )


class IsAdminRole(IsApprovedAdmin):
    """
    General Admin permission.
    Includes approved normal Admins and Superadmins.
    """
    pass



class IsSuperadmin(permissions.BasePermission):
    """
    Allows active Superadmin accounts.
    Superadmin does not require Admin approval.
    """

    def has_permission(self, request, view):
        user = request.user

        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role == User.Role.ADMIN
            and user.is_staff
            and user.is_superuser
        )


class IsMerchantRole(permissions.BasePermission):

    def has_permission(self, request, view):
        user = request.user

        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role == User.Role.MERCHANT
        )


# ============================================================
# STOCK RESERVATION HELPER
# ============================================================

def _release_order_reservations(order, user, note):
    """
    Release reserved quantities for an order being rejected
    or cancelled.
    """

    items = list(
        order.items.select_related("product").order_by("product_id")
    )

    product_ids = [
        item.product_id
        for item in items
        if item.product_id is not None
    ]

    products = {
        product.pk: product
        for product in Product.objects.select_for_update()
        .filter(pk__in=product_ids)
        .order_by("pk")
    }

    for item in items:

        if item.product_id is None:
            continue

        product = products[item.product_id]

        if product.reserved_quantity < item.quantity:
            raise ValidationError(
                f"Reserved stock is inconsistent for "
                f"{product.product_name}."
            )

        stock = product.stock_quantity

        product.reserved_quantity -= item.quantity

        product.save(
            update_fields=["reserved_quantity", "updated_at"]
        )

        StockMovement.objects.create(
            product=product,
            order_item=item,
            created_by=user,
            movement_type=StockMovement.MovementType.RELEASE,
            quantity_change=-item.quantity,
            stock_before=stock,
            stock_after=stock,
            note=note[:255],
        )


# ============================================================
# ADMIN AUTHENTICATION
# ============================================================

class AdminLoginView(APIView):

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):

        serializer = AdminLoginSerializer(
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]
        token = serializer.validated_data["token"]

        is_superadmin = user.is_superuser

        return Response(
            {
                "message": "Admin login successful.",
                "token": token.key,
                "user": UserSerializer(user).data,
                "is_superadmin": is_superadmin,
                "permissions": get_user_permissions(user),
                "redirect": (
                    "/superadmin/dashboard"
                    if is_superadmin
                    else "/admin/dashboard"
                ),
            },
            status=status.HTTP_200_OK,
        )


class AdminRegistrationView(APIView):
    """
    Only Superadmin can register normal Admin accounts.
    Newly registered Admins must be approved.
    """

    authentication_classes = [TokenAuthentication]
    permission_classes = [IsSuperadmin]

    def post(self, request):

        serializer = AdminRegistrationSerializer(
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        admin = serializer.save()

        return Response(
            {
                "message": (
                    "Admin registration successful. "
                    "The account is waiting for approval."
                ),
                "admin": UserSerializer(admin).data,
            },
            status=status.HTTP_201_CREATED,
        )


class PendingAdminListView(APIView):

    authentication_classes = [TokenAuthentication]
    permission_classes = [IsSuperadmin]

    def get(self, request):

        pending_admins = User.objects.filter(
            role=User.Role.ADMIN,
            is_superuser=False,
            admin_status="pending",
        ).order_by("-date_joined")

        serializer = UserSerializer(
            pending_admins,
            many=True,
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )


class AdminApprovalView(APIView):

    authentication_classes = [TokenAuthentication]
    permission_classes = [IsSuperadmin]

    def patch(self, request, pk):

        try:
            admin = User.objects.get(
                pk=pk,
                role=User.Role.ADMIN,
                is_superuser=False,
            )
        except User.DoesNotExist:
            return Response(
                {"detail": "Admin account not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if admin.admin_status != "pending":
            return Response(
                {
                    "detail": (
                        "Only pending Admin accounts "
                        "can be approved or rejected."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = AdminApprovalSerializer(
            admin,
            data=request.data,
            partial=True,
            context={
                "request": request,
                "admin": admin,
            },
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(
            {
                "message": "Admin approval status updated.",
                "admin": UserSerializer(admin).data,
            },
            status=status.HTTP_200_OK,
        )


class AdminProfileView(APIView):

    authentication_classes = [TokenAuthentication]
    permission_classes = [IsApprovedAdmin]

    def get(self, request):

        return Response(
            {
                "user": UserSerializer(request.user).data,
                "is_superadmin": request.user.is_superuser,
                "permissions": get_user_permissions(request.user),
            },
            status=status.HTTP_200_OK,
        )


# ============================================================
# USER VIEWSET
# CUSTOMER / MERCHANT MANAGEMENT
# ============================================================

class UserViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):

    queryset = User.objects.all()

    def get_permissions(self):

        if self.action == "register":
            return [AllowAny()]

        if self.action in (
            "list",
            "retrieve",
            "update",
            "partial_update",
            "destroy",
        ):
            return [IsAdminRole()]

        return [IsAuthenticated()]

    def get_serializer_class(self):

        if self.action == "register":
            return UserRegistrationSerializer

        if self.action in ("me", "update_me"):
            return ProfileSerializer

        return UserSerializer

    def get_queryset(self):

        user = self.request.user

        if not user.is_authenticated:
            return User.objects.none()

        if user.role == User.Role.ADMIN:

            return User.objects.filter(
                role__in=[
                    User.Role.CUSTOMER,
                    User.Role.MERCHANT,
                ]
            )

        return User.objects.filter(pk=user.pk)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[AllowAny],
    )
    def register(self, request):

        serializer = UserRegistrationSerializer(
            data=request.data,
            context=self.get_serializer_context(),
        )

        serializer.is_valid(raise_exception=True)

        user = serializer.save()

        return Response(
            UserSerializer(
                user,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[IsAuthenticated],
    )
    def me(self, request):

        return Response(
            ProfileSerializer(
                request.user,
                context=self.get_serializer_context(),
            ).data
        )

    @action(
        detail=False,
        methods=["patch"],
        permission_classes=[IsAuthenticated],
        url_path="update-me",
    )
    def update_me(self, request):

        serializer = ProfileSerializer(
            request.user,
            data=request.data,
            partial=True,
            context=self.get_serializer_context(),
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data)

    def update(self, request, *args, **kwargs):

        partial = kwargs.pop("partial", False)
        instance = self.get_object()

        if instance.role == User.Role.ADMIN:
            raise PermissionDenied(
                "You cannot modify another Admin account here."
            )

        serializer = UserSerializer(
            instance,
            data=request.data,
            partial=partial,
            context=self.get_serializer_context(),
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):

        kwargs["partial"] = True

        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):

        user = self.get_object()

        if user.pk == request.user.pk:
            raise PermissionDenied(
                "You cannot deactivate your own account."
            )

        if user.role == User.Role.ADMIN:
            raise PermissionDenied(
                "Normal Admins cannot deactivate Admin accounts."
            )

        user.is_active = False

        user.save(update_fields=["is_active"])

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )


# ============================================================
# CUSTOMER LOGIN
# ============================================================

class UserLoginView(APIView):

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):

        serializer = UserLoginSerializer(
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]
        token = serializer.validated_data["token"]

        return Response(
            {
                "message": "Login successful",
                "token": token.key if hasattr(token, "key") else token,
                "user": UserSerializer(user).data,
                "permissions": get_user_permissions(user),
            },
            status=status.HTTP_200_OK,
        )


# ============================================================
# SHOP MANAGEMENT
# ============================================================

class ShopViewSet(viewsets.ModelViewSet):

    queryset = Shop.objects.select_related(
        "merchant",
        "approved_by",
    )

    serializer_class = ShopSerializer

    def get_permissions(self):

        if self.action == "create":
            return [IsMerchantRole()]

        if self.action in ("moderate", "destroy"):
            return [IsAdminRole()]

        if self.action in ("update", "partial_update"):
            return [IsAuthenticated()]

        return [AllowAny()]

    def get_queryset(self):

        queryset = super().get_queryset()
        user = self.request.user

        if user.is_authenticated and user.role == User.Role.ADMIN:
            return queryset

        if user.is_authenticated and user.role == User.Role.MERCHANT:
            return queryset.filter(merchant=user)

        return queryset.filter(
            status=Shop.Status.APPROVED,
            is_active=True,
        )

    def perform_update(self, serializer):

        shop = self.get_object()
        user = self.request.user

        if user.role == User.Role.ADMIN:
            serializer.save()
            return

        if (
            user.role != User.Role.MERCHANT
            or shop.merchant_id != user.pk
        ):
            raise PermissionDenied(
                "You can only edit your own shop."
            )

        serializer.save()

    def perform_destroy(self, instance):

        instance.is_active = False

        instance.save(
            update_fields=["is_active", "updated_at"]
        )

    @action(
        detail=True,
        methods=["patch"],
        permission_classes=[IsAdminRole],
    )
    def moderate(self, request, pk=None):

        shop = self.get_object()

        serializer = ShopModerationSerializer(
            shop,
            data=request.data,
            partial=True,
        )

        serializer.is_valid(raise_exception=True)

        update_data = dict(serializer.validated_data)

        if "status" in update_data:

            if update_data["status"] == Shop.Status.APPROVED:

                update_data["approved_by"] = request.user
                update_data["approved_at"] = timezone.now()

            else:

                update_data["approved_by"] = None
                update_data["approved_at"] = None

        serializer.save(**update_data)

        return Response(
            ShopSerializer(
                shop,
                context=self.get_serializer_context(),
            ).data
        )


# ============================================================
# PRODUCT CATEGORY
# ============================================================

class ProductCategoryViewSet(viewsets.ModelViewSet):

    queryset = ProductCategory.objects.all()

    serializer_class = ProductCategorySerializer

    def get_permissions(self):

        if self.action == "create":
            return [(IsAdminRole | IsMerchantRole)()]

        if self.action in (
            "update",
            "partial_update",
            "destroy",
        ):
            return [IsAdminRole()]

        return [AllowAny()]

    def get_queryset(self):

        queryset = super().get_queryset()
        user = self.request.user

        if user.is_authenticated and user.role == User.Role.ADMIN:
            return queryset

        return queryset.filter(is_active=True)

    def perform_destroy(self, instance):

        instance.is_active = False

        instance.save(update_fields=["is_active"])


# ============================================================
# PRODUCT MANAGEMENT
# ============================================================

class ProductViewSet(viewsets.ModelViewSet):

    queryset = Product.objects.select_related(
        "shop",
        "category",
    )

    serializer_class = ProductSerializer

    def get_permissions(self):

        if self.action in (
            "create",
            "update",
            "partial_update",
            "destroy",
        ):
            return [IsMerchantRole()]

        return [AllowAny()]

    def get_queryset(self):

        queryset = super().get_queryset()
        user = self.request.user

        if user.is_authenticated and user.role == User.Role.ADMIN:
            return queryset

        if user.is_authenticated and user.role == User.Role.MERCHANT:
            return queryset.filter(shop__merchant=user)

        return queryset.filter(
            is_active=True,
            shop__is_active=True,
            shop__status=Shop.Status.APPROVED,
            category__is_active=True,
        )

    def perform_update(self, serializer):

        product = self.get_object()

        if product.shop.merchant_id != self.request.user.pk:
            raise PermissionDenied(
                "You can only edit products from your shop."
            )

        serializer.save()

    def perform_destroy(self, instance):

        if instance.shop.merchant_id != self.request.user.pk:
            raise PermissionDenied(
                "You can only remove products from your shop."
            )

        instance.is_active = False

        instance.save(
            update_fields=["is_active", "updated_at"]
        )


# ============================================================
# CUSTOMER CART
# ============================================================

class CartViewSet(viewsets.ReadOnlyModelViewSet):

    serializer_class = CartSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):

        if self.request.user.role != User.Role.CUSTOMER:
            return Cart.objects.none()

        return (
            Cart.objects
            .filter(customer=self.request.user)
            .select_related("shop")
            .prefetch_related("items__product")
        )

    @action(
        detail=False,
        methods=["post"],
        url_path="get-or-create",
    )
    def get_or_create(self, request):

        if request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied(
                "Only customers can use a cart."
            )

        shop_id = request.data.get("shop")

        if not shop_id:
            raise ValidationError(
                {"shop": "This field is required."}
            )

        try:

            shop = Shop.objects.get(
                pk=shop_id,
                status=Shop.Status.APPROVED,
                is_active=True,
            )

        except Shop.DoesNotExist:

            raise ValidationError(
                {"shop": "Shop not found or unavailable."}
            )

        cart, _ = Cart.objects.get_or_create(
            customer=request.user,
            shop=shop,
        )

        return Response(
            CartSerializer(
                cart,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["delete"],
    )
    def clear(self, request, pk=None):

        cart = self.get_object()

        cart.items.all().delete()

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )


# ============================================================
# CART ITEMS
# ============================================================

class CartItemViewSet(viewsets.ModelViewSet):

    serializer_class = CartItemSerializer

    permission_classes = [IsAuthenticated]

    http_method_names = [
        "get",
        "post",
        "patch",
        "delete",
        "head",
        "options",
    ]

    def get_queryset(self):

        if self.request.user.role != User.Role.CUSTOMER:
            return CartItem.objects.none()

        return (
            CartItem.objects
            .filter(cart__customer=self.request.user)
            .select_related(
                "product",
                "cart",
                "product__shop",
            )
        )

    def create(self, request, *args, **kwargs):

        if request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied(
                "Only customers can add cart items."
            )

        serializer = self.get_serializer(data=request.data)

        serializer.is_valid(raise_exception=True)

        product = serializer.validated_data["product"]
        requested_quantity = serializer.validated_data["quantity"]

        with transaction.atomic():

            try:

                product = (
                    Product.objects
                    .select_for_update()
                    .select_related("shop")
                    .get(pk=product.pk)
                )

            except Product.DoesNotExist:

                raise ValidationError(
                    {"product": "Product not found."}
                )

            if (
                not product.is_active
                or not product.shop.is_active
                or product.shop.status != Shop.Status.APPROVED
            ):
                raise ValidationError(
                    {"product": "This product is not available."}
                )

            if requested_quantity > product.available_quantity:

                raise ValidationError({
                    "quantity": (
                        "Requested quantity exceeds available stock."
                    )
                })

            cart, _ = Cart.objects.get_or_create(
                customer=request.user,
                shop=product.shop,
            )

            item, created = CartItem.objects.get_or_create(
                cart=cart,
                product=product,
                defaults={"quantity": requested_quantity},
            )

            if not created:

                new_quantity = item.quantity + requested_quantity

                if new_quantity > product.available_quantity:

                    raise ValidationError({
                        "quantity": (
                            "Requested total quantity exceeds "
                            "available stock."
                        )
                    })

                item.quantity = new_quantity

                item.save(update_fields=["quantity"])

        return Response(
            self.get_serializer(item).data,
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            ),
        )

    def perform_update(self, serializer):

        item = self.get_object()

        if item.cart.customer_id != self.request.user.pk:
            raise PermissionDenied()

        product = item.product

        requested_quantity = serializer.validated_data.get(
            "quantity",
            item.quantity,
        )

        if requested_quantity > product.available_quantity:

            raise ValidationError({
                "quantity": (
                    "Requested quantity exceeds available stock."
                )
            })

        serializer.save(cart=item.cart)


# ============================================================
# ORDERS
# ============================================================

class OrderViewSet(viewsets.ReadOnlyModelViewSet):

    serializer_class = OrderSerializer

    permission_classes = [IsAuthenticated]

    def get_queryset(self):

        user = self.request.user

        queryset = (
            Order.objects
            .select_related("customer", "shop")
            .prefetch_related("items", "payments")
        )

        if user.role == User.Role.ADMIN:
            return queryset

        if user.role == User.Role.MERCHANT:
            return queryset.filter(shop__merchant=user)

        return queryset.filter(customer=user)

    # --------------------------------------------------------
    # CHECKOUT
    # --------------------------------------------------------

    @action(
        detail=False,
        methods=["post"],
        url_path="checkout",
    )
    def checkout(self, request):

        if request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied(
                "Only customers can check out."
            )

        input_serializer = CheckoutSerializer(
            data=request.data
        )

        input_serializer.is_valid(raise_exception=True)

        data = input_serializer.validated_data

        with transaction.atomic():

            try:

                cart = (
                    Cart.objects
                    .select_for_update()
                    .select_related("shop")
                    .get(
                        pk=data["cart"],
                        customer=request.user,
                    )
                )

            except Cart.DoesNotExist:

                raise ValidationError(
                    {"cart": "Cart not found."}
                )

            cart_items = list(
                cart.items
                .select_related("product")
                .order_by("product_id")
            )

            if not cart_items:

                raise ValidationError(
                    {"cart": "Cannot check out an empty cart."}
                )

            product_ids = [
                item.product_id
                for item in cart_items
            ]

            locked_products = list(
                Product.objects
                .select_for_update()
                .select_related("shop", "category")
                .filter(pk__in=product_ids)
                .order_by("pk")
            )

            products_by_id = {
                product.pk: product
                for product in locked_products
            }

            total = Decimal("0.00")
            line_totals = {}

            for item in cart_items:

                product = products_by_id.get(item.product_id)

                if product is None:

                    raise ValidationError({
                        "cart": (
                            "A product in this cart no longer exists."
                        )
                    })

                if (
                    not product.is_active
                    or product.shop_id != cart.shop_id
                    or not product.shop.is_active
                    or product.shop.status != Shop.Status.APPROVED
                    or not product.category.is_active
                ):

                    raise ValidationError({
                        "cart": (
                            f"{product.product_name} is unavailable."
                        )
                    })

                if item.quantity > product.available_quantity:

                    raise ValidationError({
                        "cart": (
                            f"Insufficient stock for "
                            f"{product.product_name}."
                        )
                    })

                line_total = (
                    product.price * item.quantity
                ).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP,
                )

                line_totals[item.pk] = line_total

                total += line_total

            order = Order.objects.create(
                customer=request.user,
                shop=cart.shop,
                order_status=Order.Status.PENDING_PAYMENT,
                subtotal=total,
                total_amount=total,
                customer_note=data.get("customer_note", ""),
            )

            for item in cart_items:

                product = products_by_id[item.product_id]

                stock_before = product.stock_quantity

                line_total = line_totals[item.pk]

                order_item = OrderItem.objects.create(
                    order=order,
                    product=product,
                    product_code=product.product_code,
                    product_name=product.product_name,
                    unit=product.unit,
                    unit_price=product.price,
                    quantity=item.quantity,
                    total_price=line_total,
                )

                product.reserved_quantity += item.quantity

                product.save(
                    update_fields=[
                        "reserved_quantity",
                        "updated_at",
                    ]
                )

                StockMovement.objects.create(
                    product=product,
                    order_item=order_item,
                    created_by=request.user,
                    movement_type=(
                        StockMovement.MovementType.RESERVATION
                    ),
                    quantity_change=item.quantity,
                    stock_before=stock_before,
                    stock_after=stock_before,
                    note=(
                        f"Reserved for order {order.order_number}"
                    ),
                )

            Payment.objects.create(
                order=order,
                amount=total,
                currency="MMK",
                wallet_phone_snapshot=cart.shop.wallet_phone,
                payment_status=Payment.Status.PENDING,
            )

            cart.items.all().delete()

        order.refresh_from_db()

        return Response(
            OrderSerializer(
                order,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_201_CREATED,
        )

    # --------------------------------------------------------
    # UPDATE ORDER STATUS
    # Merchant only. Admin is read-only.
    # --------------------------------------------------------

    @action(
        detail=True,
        methods=["patch"],
        url_path="status",
    )
    def update_status(self, request, pk=None):

        order = self.get_object()
        user = request.user

        if user.role != User.Role.MERCHANT:

            raise PermissionDenied(
                "Only the order's merchant can update order status."
            )

        if order.shop.merchant_id != user.pk:

            raise PermissionDenied(
                "You can only update orders for your own shop."
            )

        serializer = OrderStatusUpdateSerializer(
            order,
            data=request.data,
            partial=True,
        )

        serializer.is_valid(raise_exception=True)

        new_status = serializer.validated_data.get(
            "order_status"
        )

        if new_status == Order.Status.COMPLETED:

            if order.order_status != Order.Status.PROCESSING:

                raise ValidationError({
                    "order_status": (
                        "Only processing orders can be completed."
                    )
                })

        elif new_status in (
            Order.Status.CANCELLED,
            Order.Status.REJECTED,
        ):

            if order.order_status not in (
                Order.Status.PENDING_PAYMENT,
                Order.Status.PAYMENT_REVIEW,
            ):

                raise ValidationError({
                    "order_status": (
                        "Only unpaid or payment-review orders "
                        "can be cancelled or rejected."
                    )
                })

        else:

            raise ValidationError({
                "order_status": (
                    "Use payment verification to start processing. "
                    "This endpoint supports completed, cancelled, "
                    "or rejected."
                )
            })

        with transaction.atomic():

            order = (
                Order.objects
                .select_for_update()
                .get(pk=order.pk)
            )

            if new_status in (
                Order.Status.CANCELLED,
                Order.Status.REJECTED,
            ):

                _release_order_reservations(
                    order,
                    user,
                    f"Released for order {order.order_number}",
                )

            order.order_status = new_status

            order.save(
                update_fields=[
                    "order_status",
                    "updated_at",
                ]
            )

        return Response(
            OrderSerializer(
                order,
                context=self.get_serializer_context(),
            ).data
        )


# ============================================================
# PAYMENTS
# ============================================================

class PaymentViewSet(viewsets.ReadOnlyModelViewSet):

    serializer_class = PaymentSerializer

    permission_classes = [IsAuthenticated]

    def get_queryset(self):

        queryset = Payment.objects.select_related(
            "order",
            "verified_by",
            "order__shop",
            "order__customer",
        )

        user = self.request.user

        if user.role == User.Role.ADMIN:
            return queryset

        if user.role == User.Role.MERCHANT:
            return queryset.filter(
                order__shop__merchant=user
            )

        return queryset.filter(
            order__customer=user
        )

    # --------------------------------------------------------
    # CUSTOMER SUBMITS TRANSACTION
    # --------------------------------------------------------

    @action(
        detail=True,
        methods=["patch"],
        url_path="submit-transaction",
    )
    def submit_transaction(self, request, pk=None):

        payment = self.get_object()

        if (
            request.user.role != User.Role.CUSTOMER
            or payment.order.customer_id != request.user.pk
        ):

            raise PermissionDenied(
                "You can only submit transaction details "
                "for your own order."
            )

        with transaction.atomic():

            payment = (
                Payment.objects
                .select_for_update()
                .select_related("order")
                .get(pk=payment.pk)
            )

            order = (
                Order.objects
                .select_for_update()
                .get(pk=payment.order_id)
            )

            serializer = PaymentSubmissionSerializer(
                payment,
                data=request.data,
                partial=True,
                context=self.get_serializer_context(),
            )

            serializer.is_valid(raise_exception=True)

            payment = serializer.save()

            order.order_status = Order.Status.PAYMENT_REVIEW

            order.save(
                update_fields=[
                    "order_status",
                    "updated_at",
                ]
            )

        return Response(
            PaymentSerializer(
                payment,
                context=self.get_serializer_context(),
            ).data
        )

    # --------------------------------------------------------
    # MERCHANT VERIFIES PAYMENT
    # Admin is read-only.
    # --------------------------------------------------------

    @action(
        detail=True,
        methods=["patch"],
        url_path="verify",
    )
    def verify(self, request, pk=None):

        payment = self.get_object()
        user = request.user

        is_order_merchant = (
            user.role == User.Role.MERCHANT
            and payment.order.shop.merchant_id == user.pk
        )

        if not is_order_merchant:

            raise PermissionDenied(
                "Only the order's merchant can verify payment."
            )

        with transaction.atomic():

            payment = (
                Payment.objects
                .select_for_update()
                .select_related("order", "order__shop")
                .get(pk=payment.pk)
            )

            order = (
                Order.objects
                .select_for_update()
                .get(pk=payment.order_id)
            )

            serializer = PaymentReviewSerializer(
                data=request.data,
                context={"payment": payment},
            )

            serializer.is_valid(raise_exception=True)

            decision = serializer.validated_data[
                "payment_status"
            ]

            rejection_reason = serializer.validated_data.get(
                "rejection_reason",
                "",
            )

            if order.order_status != Order.Status.PAYMENT_REVIEW:

                raise ValidationError(
                    "This order is not awaiting payment review."
                )

            payment.payment_status = decision
            payment.verified_by = user
            payment.verified_at = timezone.now()

            payment.rejection_reason = (
                rejection_reason
                if decision == Payment.Status.REJECTED
                else ""
            )

            payment.save(
                update_fields=[
                    "payment_status",
                    "verified_by",
                    "verified_at",
                    "rejection_reason",
                    "updated_at",
                ]
            )

            if decision == Payment.Status.VERIFIED:

                items = list(
                    order.items
                    .select_related("product")
                    .order_by("product_id")
                )

                product_ids = [
                    item.product_id
                    for item in items
                    if item.product_id is not None
                ]

                products = {
                    product.pk: product
                    for product in Product.objects.select_for_update()
                    .filter(pk__in=product_ids)
                    .order_by("pk")
                }

                for item in items:

                    if item.product_id is None:

                        raise ValidationError(
                            "An order product is missing; "
                            "payment cannot be verified."
                        )

                    product = products[item.product_id]

                    if product.reserved_quantity < item.quantity:

                        raise ValidationError(
                            f"Reserved stock is inconsistent for "
                            f"{product.product_name}."
                        )

                    if product.stock_quantity < item.quantity:

                        raise ValidationError(
                            f"Insufficient stock for "
                            f"{product.product_name}."
                        )

                    stock_before = product.stock_quantity

                    product.stock_quantity -= item.quantity
                    product.reserved_quantity -= item.quantity

                    product.save(
                        update_fields=[
                            "stock_quantity",
                            "reserved_quantity",
                            "updated_at",
                        ]
                    )

                    StockMovement.objects.create(
                        product=product,
                        order_item=item,
                        created_by=user,
                        movement_type=(
                            StockMovement.MovementType.SALE
                        ),
                        quantity_change=-item.quantity,
                        stock_before=stock_before,
                        stock_after=product.stock_quantity,
                        note=(
                            f"Verified payment for order "
                            f"{order.order_number}"
                        ),
                    )

                order.order_status = Order.Status.PROCESSING

                order.save(
                    update_fields=[
                        "order_status",
                        "updated_at",
                    ]
                )

            else:

                # Keep reserved stock so the customer can submit
                # corrected transaction details.

                order.order_status = Order.Status.PENDING_PAYMENT

                order.save(
                    update_fields=[
                        "order_status",
                        "updated_at",
                    ]
                )

        return Response(
            PaymentSerializer(
                payment,
                context=self.get_serializer_context(),
            ).data
        )


# ============================================================
# STOCK MOVEMENTS
# ============================================================

class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):

    serializer_class = StockMovementSerializer

    permission_classes = [IsAuthenticated]

    def get_queryset(self):

        queryset = StockMovement.objects.select_related(
            "product",
            "created_by",
            "order_item",
        )

        user = self.request.user

        if user.role == User.Role.ADMIN:
            return queryset

        if user.role == User.Role.MERCHANT:

            return queryset.filter(
                product__shop__merchant=user
            )

        return queryset.none()


# ============================================================
# ORDER ITEMS
# ============================================================

class OrderItemViewSet(viewsets.ReadOnlyModelViewSet):

    serializer_class = OrderItemSerializer

    permission_classes = [IsAuthenticated]

    def get_queryset(self):

        user = self.request.user

        queryset = OrderItem.objects.select_related(
            "order",
            "product",
            "order__shop",
            "order__customer",
        )

        if user.role == User.Role.ADMIN:
            return queryset

        if user.role == User.Role.MERCHANT:

            return queryset.filter(
                order__shop__merchant=user
            )

        return queryset.filter(
            order__customer=user
        )


# ============================================================
# MERCHANT REGISTRATION
# ============================================================

class MerchantRegistrationView(APIView):

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):

        serializer = MerchantRegistrationSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        result = serializer.save()

        merchant = result["merchant"]
        shop = result["shop"]

        return Response(
            {
                "message": (
                    "Merchant registration successful. "
                    "Your shop is waiting for approval."
                ),
                "merchant": {
                    "user_id": merchant.user_id,
                    "username": merchant.username,
                    "email": merchant.email,
                    "full_name": merchant.full_name,
                    "phone": merchant.phone,
                    "address": merchant.address,
                    "role": merchant.role,
                },
                "shop": {
                    "shop_id": shop.shop_id,
                    "shop_name": shop.shop_name,
                    "shop_description": shop.shop_description,
                    "phone": shop.phone,
                    "address": shop.address,
                    "wallet_phone": shop.wallet_phone,
                    "status": shop.status,
                },
            },
            status=status.HTTP_201_CREATED,
        )


# ============================================================
# MERCHANT LOGIN
# ============================================================

class MerchantLoginView(APIView):

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):

        serializer = MerchantLoginSerializer(
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]
        shop = serializer.validated_data["shop"]
        token = serializer.validated_data["token"]

        return Response(
            {
                "message": "Merchant login successful.",
                "token": token.key,
                "merchant": {
                    "user_id": user.user_id,
                    "username": user.username,
                    "email": user.email,
                    "full_name": user.full_name,
                    "phone": user.phone,
                    "address": user.address,
                    "role": user.role,
                },
                "shop": {
                    "shop_id": shop.shop_id,
                    "shop_name": shop.shop_name,
                    "status": shop.status,
                },
                "permissions": get_user_permissions(user),
            },
            status=status.HTTP_200_OK,
        )


# ============================================================
# MERCHANT PROFILE
# ============================================================

class MerchantProfileView(APIView):

    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def check_merchant(self, request):

        if request.user.role != User.Role.MERCHANT:

            return Response(
                {"detail": "Merchant access only."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:

            shop = request.user.shop

        except Exception:

            return Response(
                {"detail": "Merchant shop not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not shop.is_active or shop.status == "suspended":

            return Response(
                {
                    "detail": (
                        "This shop is suspended or inactive."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        return None

    def get(self, request):

        error_response = self.check_merchant(request)

        if error_response:
            return error_response

        serializer = MerchantProfileSerializer(request.user)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def patch(self, request):

        error_response = self.check_merchant(request)

        if error_response:
            return error_response

        serializer = MerchantProfileSerializer(
            request.user,
            data=request.data,
            partial=True,
        )

        serializer.is_valid(raise_exception=True)

        serializer.save()

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )
