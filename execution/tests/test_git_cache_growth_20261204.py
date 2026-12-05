"""A normal review must not disable immutable caching as loose objects grow."""
import subprocess
import unittest
from unittest.mock import patch

from execution.tests import test_successor_git_reads_20261122 as original
from execution import git_validation_cache as cache
import sync_v376_successor_test_support as sync


class CacheGrowthTests(original.RevalidatedEvidenceTests):
    def test_review_growth_reuses_only_unchanged_objects(self):
        for index in range(200):
            subprocess.run(['git', 'hash-object', '-w', '--stdin'], cwd=self.root,
                           input=('review-growth-object-' + str(index)).encode(),
                           check=True, capture_output=True)
        count = len(list((self.root / '.git/objects').rglob('*')))
        self.assertGreater(count, 256)
        self.assertLess(count, cache.MAX_OBJECT_STORE_ENTRIES)
        with patch.object(cache, 'MAX_OBJECT_STORE_ENTRIES', 256):
            self.assertIsNone(cache._object_store_signature(str(self.root)))
        self.assertIsNotNone(cache._cache_context(str(self.root)))
        expected = self.aggregate()
        before = sync._v646_immutable_commit_evidence.cache_info()
        self.assertEqual(expected, self.aggregate())
        self.assertGreater(sync._v646_immutable_commit_evidence.cache_info().hits, before.hits)
        # More entries permit reuse, but never preserve approval after a
        # pinned object changes, even with its old mtime restored.
        self.test_object_corruption_rejects_stale_digest()


def load_tests(loader, standard_tests, pattern):
    # Reuse the historical fixture without rerunning its inherited suites.
    return unittest.TestSuite([
        CacheGrowthTests('test_review_growth_reuses_only_unchanged_objects'),
    ])
