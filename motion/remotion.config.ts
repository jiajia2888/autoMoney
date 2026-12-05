import {Config} from '@remotion/cli/config';
import {existsSync} from 'node:fs';
import {join} from 'node:path';

// Reuse the browser already used by autoMoney's local page checks.
const chrome = join(process.env.LOCALAPPDATA || '', 'Google', 'Chrome', 'Application', 'chrome.exe');
if (existsSync(chrome)) Config.setBrowserExecutable(chrome);
