import tempfile
import unittest
from pathlib import Path

from evolve.library import PIPELINE, Store
from evolve.library.revision import Revision

from tests import fixture
from tests.test_library import fixed


class LibraryChanges(unittest.TestCase):
    def test_refresh_only_applies_admitted_changes(self):
        bundled = fixture.original()
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "library.db")
            head = store.publish([bundled.get(k) for k in bundled.families], expected=store.empty.id)
            reader = store.reader()
            old = reader.search
            previous = Revision.build(old, PIPELINE * 64)
            for additions in ([bundled.get(k) for k in bundled.relations], [fixed("another", 7491)]):
                head = store.publish(additions, expected=head.id)
                search = reader.refresh()
                rebuilt = head.search()
                self.assertEqual(search.catalog.id, head.id)
                for field in ("adjacent", "scopes", "lengths", "postings"):
                    self.assertEqual(getattr(search, field), getattr(rebuilt, field))
                updated = previous.refresh(search)
                self.assertEqual(updated.rows, Revision.build(rebuilt, updated.program).rows)
                self.assertEqual(previous.search.catalog.id, old.catalog.id)
                self.assertIs(search, reader.refresh())
                if updated.search.postings.keys() == previous.search.postings.keys():
                    self.assertIs(updated.rows, previous.rows)
            self.assertNotEqual(search.catalog.id, old.catalog.id)
