import io
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

import assethub


class DownloadTests(unittest.TestCase):
    def save(self, folder, command, data=b'image'):
        response = io.BytesIO(data)
        response.getheader = {
            'Content-Disposition': f'filename="asset-166-{command}.jpg"',
            'Content-Length': '5',
        }.get
        args = SimpleNamespace(id=166, command=command, output=folder)
        return assethub.download(response, args)

    @unittest.skipUnless(os.name == 'nt', 'Windows DACL inheritance')
    def test_inherits_like_an_ordinary_file(self):
        # TemporaryDirectory itself has a private DACL on Python 3.13.
        import uuid
        folder = Path.cwd() / uuid.uuid4().hex
        folder.mkdir()
        try:
            (folder / 'ordinary').write_bytes(b'image')
            for command in ('preview', 'download'):
                self.save(folder, command)
            subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                '$ErrorActionPreference="Stop"; '
                '$ref=[IO.File]::GetAccessControl((Resolve-Path ordinary).Path).Sddl; '
                'foreach($file in Get-ChildItem *.jpg){'
                'if([IO.File]::GetAccessControl($file.FullName).Sddl -ne $ref){Write-Output $file.Name; exit 1}}'],
                cwd=folder, check=True)
        finally:
            for path in folder.iterdir():
                path.unlink()
            folder.rmdir()

    def test_conflict_and_cleanup(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            with self.assertRaisesRegex(ValueError, 'Incomplete'):
                self.save(folder, 'download', b'x')
            self.assertEqual(list(folder.iterdir()), [])
            dest = Path(self.save(folder, 'download')['path'])
            self.assertEqual(self.save(folder, 'download')['status'], 'unchanged')
            with self.assertRaisesRegex(ValueError, 'Different'):
                self.save(folder, 'download', b'other')
            self.assertEqual(dest.read_bytes(), b'image')
            self.assertEqual(list(folder.iterdir()), [dest])


