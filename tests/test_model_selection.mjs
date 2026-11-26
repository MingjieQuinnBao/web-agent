import test from 'node:test';
import assert from 'node:assert/strict';
import {resolveModelId} from '../interview_agent/web/static/js/model-selection.js';
const models=['deepseek-flash','deepseek-v4-pro'];
test('new and legacy default selections resolve to concrete Flash',()=>{
 for(const old of [undefined,'','auto'])assert.equal(resolveModelId(old,models),'deepseek-flash');
});
test('returning to a conversation keeps its explicit model',()=>{
 assert.equal(resolveModelId('deepseek-v4-pro',models),'deepseek-v4-pro');
});
test('offline preview uses an available concrete model',()=>{
 assert.equal(resolveModelId('auto',['local-preview']),'local-preview');
});
