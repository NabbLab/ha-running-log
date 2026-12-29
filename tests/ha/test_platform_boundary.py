"""Source witness for both pinned Core releases, not an HTTP acceptance test."""
import ast
from importlib.util import find_spec
from pathlib import Path
import unittest


class PlatformBoundaryTests(unittest.TestCase):
    def test_native_options_index_and_continuation_require_config_edit_admin(self):
        core = Path(find_spec('homeassistant').origin).parent
        module = ast.parse((core / 'components/config/config_entries.py').read_text())
        paths = {
            'OptionManagerFlowIndexView': {'post'},
            'OptionManagerFlowResourceView': {'get', 'post'},
        }
        observed = {}
        for node in module.body:
            if not isinstance(node, ast.ClassDef) or node.name not in paths:
                continue
            methods = set()
            for method in node.body:
                if not isinstance(method, ast.AsyncFunctionDef) or method.name not in paths[node.name]:
                    continue
                auth = next((d for d in method.decorator_list if isinstance(d, ast.Call)
                             and isinstance(d.func, ast.Name) and d.func.id == 'require_admin'), None)
                self.assertIsNotNone(auth, f'{node.name}.{method.name}')
                self.assertEqual({kw.arg: kw.value.id for kw in auth.keywords},
                                 {'perm_category': 'CAT_CONFIG_ENTRIES', 'permission': 'POLICY_EDIT'})
                methods.add(method.name)
            observed[node.name] = methods
        self.assertEqual(observed, paths)
