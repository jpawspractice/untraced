import unittest

from untraced.codescan import scan_source_text

C_SRC = """#include <stdio.h>

/* @req SG-F-01 */
int handle_reading(int seq)
{
    return seq;
}

// @req SG-T-02 @test T-06
static int timed_send(void)
{
    return 0;
}
"""


class CodeScanTests(unittest.TestCase):
    def test_function_scope_attribution(self):
        links = scan_source_text(C_SRC, "src/qnx/server.c")
        self.assertEqual(len(links), 2)
        self.assertEqual(links[0].function, "handle_reading")
        self.assertEqual(links[0].code_unit_id,
                         "CU:src/qnx/server.c:handle_reading")
        self.assertEqual(links[0].req_ids, ["SG-F-01"])
        self.assertEqual(links[1].req_ids, ["SG-T-02"])
        self.assertEqual(links[1].test_ids, ["T-06"])

    def test_file_scope_fallback_beyond_window(self):
        filler = "\n".join(f"/* filler {i} */" for i in range(45))
        src = f"/* @req SG-X-01 */\n{filler}\nint far_away(void)\n{{\n}}\n"
        links = scan_source_text(src, "src/qnx/far.c")
        self.assertEqual(len(links), 1)
        self.assertIsNone(links[0].function)
        self.assertTrue(links[0].code_unit_id.endswith(":__file__"))

    def test_no_annotations_no_links(self):
        self.assertEqual(scan_source_text("int main(void){}\n", "a.c"), [])


if __name__ == "__main__":
    unittest.main()
