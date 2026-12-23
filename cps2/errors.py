class MissingField(KeyError):
    """A game pack does not declare a field a reader requires.

    This is deliberately NOT a default-to-zero. phobos's anim_table_for()
    handed the wrong address convention returned 0 entries and no error,
    and that silence cost a session. An absent field must be loud.
    """


class VerificationError(AssertionError):
    """A claim failed to verify against the ROM."""
