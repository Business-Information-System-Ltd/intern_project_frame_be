from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CartItemViewSet,
    CartViewSet,
    MerchantLoginView,
    MerchantProfileView,
    MerchantRegistrationView,
    OrderItemViewSet,
    OrderViewSet,
    PaymentViewSet,
    ProductCategoryViewSet,
    ProductViewSet,
    ShopViewSet,
    StockMovementViewSet,
    UserLoginView,
    UserViewSet,
)

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("shops", ShopViewSet, basename="shop")
router.register("categories", ProductCategoryViewSet, basename="category")
router.register("products", ProductViewSet, basename="product")
router.register("carts", CartViewSet, basename="cart")
router.register("cart-items", CartItemViewSet, basename="cart-item")
router.register("orders", OrderViewSet, basename="order")
router.register("order-items", OrderItemViewSet, basename="order-item")
router.register("payments", PaymentViewSet, basename="payment")
router.register(
    "stock-movements",
    StockMovementViewSet,
    basename="stock-movement",
)

urlpatterns = [
    path(
    "merchant/register/",
    MerchantRegistrationView.as_view(),
    name="merchant-register",
),
path(
    "merchant/login/",
    MerchantLoginView.as_view(),
    name="merchant-login",
),
path(
    "merchant/profile/",
    MerchantProfileView.as_view(),
    name="merchant-profile",
),
    path("", include(router.urls)),
        path('login/', UserLoginView.as_view(), name='user-login'),

   
]
