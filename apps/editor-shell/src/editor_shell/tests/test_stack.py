from editor_shell.stack import PanelStack


def test_single_and_modifier_clicks() -> None:
    stack = PanelStack(("devices", "groups", "catalog"), ("devices",))
    stack.toggle_extra("catalog")
    stack.toggle_extra("groups")
    assert stack.open_keys == ("devices", "groups", "catalog")
    stack.click("groups")
    assert stack.open_keys == ("groups",)
    stack.click("groups")
    assert stack.open_keys == ()
    stack.toggle_extra("groups")
    stack.remove("groups")
    assert stack.open_keys == ()
    stack.toggle()
    assert stack.open_keys == ("groups",)


def test_fold_and_clamped_heights_survive_round_trip() -> None:
    keys = ("a", "b", "c")
    stack = PanelStack(keys, keys)
    stack.resize("a", "b", 40, {"a": 200, "b": 200, "c": 200})
    stack.fold("c")
    restored = PanelStack.from_json(stack.to_json(), keys, ("a",))
    assert restored.open_keys == keys
    assert restored.folded == {"c"}
    assert restored.heights == {"a": 120, "b": 280, "c": 200}
    restored.remove("c")
    restored.toggle_extra("c")
    assert not restored.folded
