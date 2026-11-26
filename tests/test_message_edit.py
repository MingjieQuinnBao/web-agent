import tempfile
import unittest
from pathlib import Path

from interview_agent.bootstrap import create_application
from interview_agent.config import Settings
from interview_agent.domain import Completion, ModelError, UserError


class Model:
    name = 'fake'

    def __init__(self):
        self.messages = []
        self.fail = False

    def stream(self, messages, options, on_delta, on_reasoning=lambda text: None):
        self.messages = messages
        on_delta('partial' if self.fail else 'new answer')
        if self.fail:
            raise ModelError('modelUnauthorized')
        return Completion('new answer', self.name)


class MessageEditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.model = Model()
        self.app = create_application(Settings(Path(self.temp.name)), model=self.model)
        self.sid = self.app.sessions.store.create().id
        self.app.sessions.select_skill(self.sid, '')

    def edit_target(self, turn):
        return {key: turn[key] for key in ('number', 'run_id', 'question')}

    def test_edit_earlier_message_rebuilds_context_and_preserves_old_suffix(self):
        first = self.app.chat.send(self.sid, 'first')['turn']
        target = self.app.chat.send(self.sid, 'old question')['turn']
        later = self.app.chat.send(self.sid, 'later question')['turn']
        result = self.app.chat.send(self.sid, 'edited question', edit_turn=self.edit_target(target))['turn']
        turns = self.app.sessions.get(self.sid)['turns']
        self.assertEqual(turns, [first, result])
        self.assertEqual(result['number'], 2)
        self.assertEqual([m['content'] for m in self.model.messages if m['role'] == 'user'], ['first', 'edited question'])
        self.assertEqual(result['previous_answers'][-1]['question'], 'old question')
        self.assertEqual(result['previous_answers'][-1]['following_turns'], [later])

    def test_failed_edit_keeps_history_and_retry_uses_edited_question(self):
        target = self.app.chat.send(self.sid, 'old question')['turn']
        later = self.app.chat.send(self.sid, 'later')['turn']
        body = {'message':'edited question', 'turn_number':1, 'run_id':target['run_id'], 'original_question':target['question']}
        self.model.fail = True
        failed = self.app.chat.tasks.run(self.sid, body, 'edit', lambda *a, **k: None)['task']
        self.assertEqual(failed['state'], 'failed')
        self.assertEqual(failed['turn_number'], 1)
        self.assertEqual(self.app.sessions.get(self.sid)['turns'], [target, later])
        self.model.fail = False
        recovered = self.app.chat.tasks.run(self.sid, {'task_id':failed['id'], 'mode':'continue'}, 'recover', lambda *a, **k: None)
        self.assertEqual(recovered['turn']['question'], 'edited question')
        self.assertEqual(recovered['turn']['answer'], 'partialnew answer')
        self.assertEqual(len(self.app.sessions.get(self.sid)['turns']), 1)

    def test_edit_keeps_original_files_and_does_not_consume_composer_drafts(self):
        self.app.sessions.attach(self.sid, 'original.txt', b'original', draft=True)
        target = self.app.chat.send(self.sid, 'read original')['turn']
        draft = self.app.sessions.attach(self.sid, 'draft.txt', b'unsent draft', draft=True)
        result = self.app.chat.send(self.sid, 'read it again', edit_turn=self.edit_target(target))['turn']
        self.assertEqual(result['document_ids'], target['document_ids'])
        self.assertEqual(self.app.sessions.get(self.sid)['pending_document_ids'], draft['pending_document_ids'])

    def test_stale_edit_cannot_overwrite_newer_message(self):
        target = self.app.chat.send(self.sid, 'old')['turn']
        self.app.chat.send(self.sid, 'new', edit_turn=self.edit_target(target))
        with self.assertRaises(UserError):
            self.app.chat.send(self.sid, 'stale', edit_turn=self.edit_target(target))
        self.assertEqual(self.app.sessions.get(self.sid)['turns'][0]['question'], 'new')

    def test_imported_message_without_run_id_can_be_edited(self):
        session = self.app.sessions.store.get(self.sid)
        session.turns = [{'number':1, 'question':'imported', 'answer':'old', 'run_id':''}]
        self.app.sessions.store.save(session)
        result = self.app.chat.send(self.sid, 'edited imported', edit_turn=self.edit_target(session.turns[0]))
        self.assertEqual(result['turn']['question'], 'edited imported')
        self.assertEqual(len(self.app.sessions.get(self.sid)['turns']), 1)
