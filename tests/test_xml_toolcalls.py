"""XML tool calls (``<tool_call><function=...><parameter=...>``), the format SWE-Lego follows
under configs/templates/swelego_qwen3_xml.jinja."""

from veritas.tools import parse_tool_calls


def test_xml_call_with_quotes_needs_no_escaping():
    text = ('Let me search.\n<tool_call>\n<function=execute_bash>\n<parameter=command>\n'
            'find /testbed -name "*.py" | grep "separab"\n</parameter>\n</function>\n</tool_call>')
    result = parse_tool_calls(text)
    assert not result.errors
    assert result.calls[0].name == "execute_bash"
    assert result.calls[0].arguments == {"command": 'find /testbed -name "*.py" | grep "separab"'}


def test_xml_parameter_missing_close_tag_ends_at_next_parameter():
    text = ("<tool_call>\n<function=str_replace_editor>\n<parameter=command>\nview\n"
            "<parameter=path>\n/testbed/a.py\n</parameter>\n<parameter=view_range>\n[800, 850]\n"
            "</parameter>\n</function>\n</tool_call>")
    result = parse_tool_calls(text)
    assert not result.errors
    assert result.calls[0].arguments == {"command": "view", "path": "/testbed/a.py",
                                         "view_range": [800, 850]}


def test_xml_multiline_value_keeps_inner_whitespace():
    body = "    return x\n\n    # done"
    text = ("<tool_call>\n<function=str_replace_editor>\n<parameter=command>\nstr_replace\n"
            "</parameter>\n<parameter=path>\n/testbed/a.py\n</parameter>\n<parameter=old_str>\n"
            f"{body}\n</parameter>\n<parameter=new_str>\n    return y\n</parameter>\n"
            "</function>\n</tool_call>")
    result = parse_tool_calls(text)
    assert result.calls[0].arguments["old_str"] == body


def test_bare_function_block_without_tool_call_open_tag():
    text = ("<function=str_replace_editor>\n<parameter=path>\n/testbed/a.py\n</parameter>\n"
            "<parameter=command>\nview\n</parameter>\n</function>\n</tool_call>")
    result = parse_tool_calls(text)
    assert not result.errors
    assert result.calls[0].arguments == {"path": "/testbed/a.py", "command": "view"}


def test_array_parameter_without_brackets():
    text = ("<tool_call>\n<function=str_replace_editor>\n<parameter=command>\nview\n</parameter>\n"
            "<parameter=path>\n/testbed/a.py\n</parameter>\n<parameter=view_range>\n460, 490\n"
            "</parameter>\n</function>\n</tool_call>")
    result = parse_tool_calls(text)
    assert not result.errors
    assert result.calls[0].arguments["view_range"] == [460, 490]


def test_first_valid_block_wins_over_later_malformed_one():
    text = ("Plan.\n<function=execute_bash>\n<parameter=command>ls /testbed</parameter>\n</function>\n"
            "</tool_call>\n<tool_call>\n<parameter=command>\nls /testbed\n</parameter>\n</function>\n"
            "</tool_call>")
    result = parse_tool_calls(text)
    assert result.calls and result.calls[0].name == "execute_bash"
    assert result.calls[0].arguments == {"command": "ls /testbed"}


def test_missing_function_name_is_inferred_from_parameters():
    bash = "<tool_call>\n<parameter=command>\ncd /testbed && python t.py\n</parameter>\n</function>\n</tool_call>"
    result = parse_tool_calls(bash)
    assert result.calls[0].name == "execute_bash"
    assert result.calls[0].arguments == {"command": "cd /testbed && python t.py"}
    editor = ("<tool_call>\n<parameter=command>\nview\n</parameter>\n<parameter=path>\n/testbed/a.py\n"
              "</parameter>\n</tool_call>")
    result = parse_tool_calls(editor)
    assert result.calls[0].name == "str_replace_editor"


def test_unrecoverable_block_is_still_an_error():
    result = parse_tool_calls("<tool_call>\n<parameter=thought>\nhmm\n</parameter>\n</tool_call>")
    assert not result.calls and result.errors
