import unittest
import docker
from utils.patch_vote import normalize_patch, parse_patch

class TestPatchVote(unittest.TestCase):
    def test_parse_patch(self):
        diff_text = """
diff --git a/astropy/modeling/separable.py b/astropy/modeling/separable.py
index a308e2729..893c83139 100644
--- a/astropy/modeling/separable.py
+++ b/astropy/modeling/separable.py
@@ -199,7 +199,11 @@ def _coord_matrix(model, pos, noutp):
         else:
             mat[-model.n_outputs:, -model.n_inputs:] = m
         return mat
-    if not model.separable:
+    if isinstance(model, CompoundModel):
+        left_matrix = _coord_matrix(model.left, pos, noutp)
+        right_matrix = _coord_matrix(model.right, pos, noutp)
+        return _operators[model.op](left_matrix, right_matrix)
+    elif not model.separable:
         # this does not work for more than 2 coordinates
         mat = np.zeros((noutp, model.n_inputs))
         if pos == 'left':
        
"""
        file_changes = parse_patch(diff_text)
        print(file_changes)
        self.assertEqual(len(file_changes[0]["hunks"][0]["changes"]),6)

    def test_fake_git_apply(self):
        edited_file = 'astropy/modeling/separable.py'
if __name__ == "__main__":
    unittest.main()
