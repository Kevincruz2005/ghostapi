from pages import page

from ghostapi.learn import NamedBlock, Quote, merged, picture


def test_a_wrapped_description_is_not_shown_as_a_remark():
    shown = picture(page("Item         Qty   Price\nBlood panel    1   42.75\n(CBC)\nPlease call us"))
    assert "(goes on with the text above it: (CBC))" in shown


def test_fixed_words_inside_a_quoted_remark_are_kept():
    quote = Quote(page=1, text="Sent to you in error Thank you")
    block = NamedBlock(name="note", kind="text", free_text=True, quotes=[quote])
    assert merged([block], ["Thank you", "you"])[0][1] == {1: "Sent to you in error"}
