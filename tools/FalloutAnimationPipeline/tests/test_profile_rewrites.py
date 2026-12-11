"""A real file rewrite must not disable the isolated-profile guard."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_session


class ProfileRewriteTests(unittest.TestCase):
    def setUp(self):
        self.work=tempfile.TemporaryDirectory();self.root=Path(self.work.name)
        self.plugin=self.root/'Plugins.txt';self.order=self.root/'loadorder.txt'
        self.plugin.write_text('*Rat.esp\nDisabled.esp\n');self.order.write_text('Fallout4.esm\nRat.esp\n')
        self.state={'plugins':['Fallout4.esm','Rat.esp'],'files':[{'path':str(self.plugin)},{'path':str(self.order)}]}
    def tearDown(self):self.work.cleanup()

    def check_rewrite(self,error,expected):
        original=Path.read_text;attempts=[]
        def read(path,*args,**kwargs):
            if path==self.plugin:
                attempts.append(1)
                if len(attempts)==1:raise error
            return original(path,*args,**kwargs)
        with patch.object(Path,'read_text',read),patch.object(test_session.time,'sleep') as sleep:
            self.assertEqual(test_session.profile_changes(self.state),expected)
            self.assertEqual(len(attempts),2);sleep.assert_called_once_with(.025)

    def test_game_delete_replace_gap_is_retried(self):
        self.check_rewrite(FileNotFoundError('Game is replacing Plugins.txt'),[])

    def test_game_exclusive_write_is_retried(self):
        self.check_rewrite(PermissionError('Sharing violation'),[])

    def test_actual_new_active_plugin_still_fails_after_retry(self):
        self.plugin.write_text('*Rat.esp\n*Unrequested.esp\n')
        changes=test_session.profile_changes(self.state)
        self.check_rewrite(FileNotFoundError('Replacing'),changes)
        self.assertEqual(changes[0]['observed'],['rat.esp','unrequested.esp'])

    def test_permanently_missing_file_fails_with_bounded_attempts(self):
        self.plugin.unlink()
        with patch.object(test_session.time,'sleep') as sleep:
            changed=test_session.profile_changes(self.state)
            self.assertEqual(len(changed),1);self.assertEqual(sleep.call_count,3)
            self.assertEqual(changed[0]['path'],str(self.plugin))

    def test_pinned_quest_session_leaves_manager_lists_and_restores_inis(self):
        old=self.plugin.read_bytes()
        ini=self.root/'Fallout4Custom.ini'
        original=b'[General]\r\nsLocalSavePath=Saves\\\r\n'
        ini.write_bytes(original)
        lock=self.root/'lock.json'
        with patch.object(test_session,'running_games',return_value=[]),patch.object(test_session,'preflight',return_value={}),patch.object(
                test_session,'dependencies',return_value=['Fallout4.esm','Rat.esp']):
            data=test_session.prepare('QASmoke',['Rat.esp'],local=self.root,settings=self.root,lock=lock,
                history=self.root/'history',save_subdir='QuestQA_'+'a'*32,pin_test_plugins=True)
            self.assertEqual(old,self.plugin.read_bytes())
            self.assertEqual([],test_session.profile_changes(data))
            self.plugin.write_text('Engine temporary plugin discovery list')
            ini.write_bytes(ini.read_bytes().replace(b'sTestFile1=Rat.esp',b'sTestFile1=Other.esp'))
            self.assertEqual(test_session.profile_changes(data)[0]['observed'],['other.esp'])
            test_session.restore(data['journal'],lock=lock)
        self.assertEqual(ini.read_bytes(),original)
        self.assertEqual(self.plugin.read_bytes(),old)


if __name__=='__main__':unittest.main()
