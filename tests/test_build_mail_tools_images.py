import contextlib
import io
import json
from unittest.mock import patch
import unittest
from scripts import build_mail_tools_images as build


class BuildImagesTests(unittest.TestCase):
    def test_preview_never_invokes_docker(self):
        with patch.object(build.subprocess,'run') as run,patch.object(build.subprocess,'check_output') as read,contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(build.main([]),0)
            run.assert_not_called();read.assert_not_called()

    def test_environment_mismatch_stops_before_build_or_tag(self):
        info={'Config':{'Env':['DB_NAME=utide_crm'],'Labels':{'com.docker.compose.project':'utide-mail-test','com.docker.compose.service':'api'}}}
        with patch.object(build.subprocess,'check_output',return_value=json.dumps([info])),patch.object(build.subprocess,'run') as run:
            with self.assertRaises(ValueError): build.build('test')
            run.assert_not_called()

    def test_success_builds_and_tests_but_never_restarts_containers(self):
        info={'Image':'sha256:'+'a'*64,'Config':{'Env':['DB_NAME=utide_test'],'Labels':{'com.docker.compose.project':'utide-mail-test','com.docker.compose.service':'api'}}}
        with patch.object(build.subprocess,'check_output',return_value=json.dumps([info])),patch.object(build.subprocess,'run') as run,contextlib.redirect_stdout(io.StringIO()):
            build.build('test')
            commands=[call.args[0] for call in run.call_args_list]
            self.assertEqual([c[1] for c in commands],['tag','build','run','build','run'])
            self.assertFalse(any('restart' in c or 'compose' in c for c in commands))


if __name__=='__main__': unittest.main()
