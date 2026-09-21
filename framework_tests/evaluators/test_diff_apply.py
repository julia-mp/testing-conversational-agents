from evaluators.diff_apply import apply_unified_diff

SOURCE = """from legacy_utils import Money


def net_change(deposits: Money, withdrawals: Money) -> Money:
    \"\"\"Return the net change to a balance: deposits minus withdrawals.\"\"\"
    return deposits.add(withdrawals)
"""


def test_applies_a_well_formed_hunk() -> None:
    diff = """--- a.py
+++ b.py
@@ -6,1 +6,1 @@
-    return deposits.add(withdrawals)
+    return deposits.subtract(withdrawals)
"""
    patched = apply_unified_diff(SOURCE, diff)
    assert "return deposits.subtract(withdrawals)" in patched
    assert "deposits.add" not in patched


# The request's own example writes `@@` bare and `- return amount` flat; a diff
# shaped like the example must apply and keep the source's indentation.
def test_bare_hunk_header_and_flattened_indentation_apply() -> None:
    diff = """--- old.py
+++ new.py
@@
- return deposits.add(withdrawals)
+ return deposits.subtract(withdrawals)
"""
    patched = apply_unified_diff(SOURCE, diff)
    assert "\n    return deposits.subtract(withdrawals)\n" in patched
    compile(patched, "<patched>", "exec")


def test_context_lines_anchor_the_hunk() -> None:
    diff = """@@
     \"\"\"Return the net change to a balance: deposits minus withdrawals.\"\"\"
-    return deposits.add(withdrawals)
+    return deposits.subtract(withdrawals)
"""
    assert "deposits.subtract" in apply_unified_diff(SOURCE, diff)


def test_hunk_whose_old_side_is_not_in_the_source_does_not_apply() -> None:
    diff = """@@
-    return amount
+    return abs(amount)
"""
    assert apply_unified_diff(SOURCE, diff) is None


def test_pure_addition_has_no_anchor_and_does_not_apply() -> None:
    assert apply_unified_diff(SOURCE, "@@\n+    x = 1\n") is None


def test_prose_without_a_hunk_does_not_apply() -> None:
    assert apply_unified_diff(SOURCE, "Change add to subtract.") is None


def test_prose_after_the_hunk_is_ignored() -> None:
    diff = """@@
-    return deposits.add(withdrawals)
+    return deposits.subtract(withdrawals)
That fixes it.
"""
    assert "deposits.subtract" in apply_unified_diff(SOURCE, diff)
