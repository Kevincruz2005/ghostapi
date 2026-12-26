from pages import page

from ghostapi.learn import picture


def test_a_wrapped_description_is_not_shown_as_a_remark():
    shown = picture(page("Item         Qty   Price\nBlood panel    1   42.75\n(CBC)\nPlease call us"))
    assert "(goes on with the text above it: (CBC))" in shown
