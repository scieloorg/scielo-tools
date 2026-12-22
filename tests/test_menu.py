from config.menu import WAGTAIL_MENU_GROUPS_ORDER, get_menu_order


def test_get_menu_order_known_app_returns_index_plus_one():
    assert get_menu_order("manuscript") == 1
    assert get_menu_order("journeys") == len(WAGTAIL_MENU_GROUPS_ORDER)


def test_get_menu_order_unknown_app_returns_9000():
    assert get_menu_order("unknown-app") == 9000
