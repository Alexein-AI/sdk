import type { IDataObject } from 'n8n-workflow';

export type Get = (name: string, fallback?: unknown) => unknown;

export interface Request {
	path: string;
	body: IDataObject;
}

export const BATCH = 500;

const ROUTES: Record<string, string> = { openItems: 'open_items', deleteUser: 'users/delete' };

export const route = (operation: string) => ROUTES[operation] ?? operation;

export const UNNAMED = new Set(['users']);

export const PAGED: Record<string, { key: string; max: number }> = {
	facts: { key: 'facts', max: 100 },
	items: { key: 'items', max: 200 },
	export: { key: 'records', max: 500 },
	users: { key: 'users', max: 500 },
};

export const host = (baseUrl: unknown) => String(baseUrl ?? '').replace(/(?:\/v2)?\/*$/, '');

const USER_ID = /^[!-~](?:[ -~]{0,126}[!-~])?$/;

export function checkedUser(value: unknown): string {
	const user = String(value ?? '').trim();
	if (!USER_ID.test(user)) {
		throw new Error(
			`App User "${user}" is not a usable ID: up to 128 characters, no control characters, ASCII only`,
		);
	}
	return user;
}

const text = (value: unknown) => String(value ?? '').trim();

const list = (value: unknown) =>
	(Array.isArray(value) ? value.map(String) : text(value).split(','))
		.map((part) => part.trim())
		.filter(Boolean);

function present(body: IDataObject): IDataObject {
	return Object.fromEntries(
		Object.entries(body).filter(
			([, v]) => v !== undefined && v !== '' && !(Array.isArray(v) && v.length === 0),
		),
	);
}

function parsedJson(value: string): unknown {
	try {
		return JSON.parse(value);
	} catch {
		return undefined;
	}
}

function object(value: unknown, field: string): IDataObject | undefined {
	if (value === undefined || value === null || value === '') return undefined;
	const parsed = typeof value === 'string' ? parsedJson(value) : value;
	if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
		throw new Error(`${field} must be a JSON object`);
	}
	return Object.keys(parsed).length ? (parsed as IDataObject) : undefined;
}

export function item(get: Get): IDataObject {
	const extra = (get('additionalFields', {}) ?? {}) as IDataObject;
	const said = text(get('text'));
	if (!said) throw new Error('Text is empty: there is nothing to remember');
	return present({
		text: said,
		kind: get('kind', 'message') as string,
		id: text(extra.id),
		session: text(extra.session),
		role: text(extra.role),
		author: text(extra.author),
		title: text(extra.title),
		about: list(extra.about),
		at: text(extra.at),
		expires: text(extra.expires),
		metadata: object(extra.metadata, 'Metadata'),
	});
}

function narrowed(options: IDataObject): IDataObject {
	return {
		provider: text(options.provider),
		source: text(options.source),
		kind: list(options.kind),
		filters: object(options.filters, 'Filters'),
	};
}

export function page(operation: string, get: Get, cursor?: string | null): Request {
	const returnAll = Boolean(get('returnAll', false));
	const options = (get('itemsOptions', {}) ?? {}) as IDataObject;
	return {
		path: route(operation),
		body: present({
			limit: returnAll ? PAGED[operation].max : (get('limit', 50) as number),
			cursor: returnAll ? (cursor ?? '') : text(get('cursor', '')),
			filters: operation === 'items' ? object(options.filters, 'Filters') : undefined,
		}),
	};
}

export function request(operation: string, get: Get): Request {
	if (operation in PAGED) return page(operation, get);
	const post = (body: IDataObject): Request => ({ path: route(operation), body: present(body) });
	switch (operation) {
		case 'search': {
			const options = (get('searchOptions', {}) ?? {}) as IDataObject;
			return post({
				query: text(get('query')),
				check: get('check', false) === true || get('fast', true) === false || undefined,
				before: text(options.before),
				after: text(options.after),
				...narrowed(options),
			});
		}
		case 'latest': {
			const options = (get('latestOptions', {}) ?? {}) as IDataObject;
			return post({
				k: get('k', 10) as number,
				place: text(options.place),
				after: text(options.after),
				before: text(options.before),
				...narrowed(options),
			});
		}
		case 'grep': {
			const { provider, source, kind } = narrowed((get('grepOptions', {}) ?? {}) as IDataObject);
			return post({
				pattern: text(get('pattern')),
				limit: get('limit', 50) as number,
				provider,
				source,
				kind,
			});
		}
		case 'open':
			return post({ ref: text(get('ref')) });
		case 'around':
			return post({ ref: text(get('ref')), width: get('width', 2) as number });
		case 'history':
			return post({ subject: text(get('subject')), attribute: text(get('attribute')) });
		case 'openItems': {
			const options = (get('openItemsOptions', {}) ?? {}) as IDataObject;
			return post({
				limit: get('limit', 50) as number,
				mine: options.mine as boolean | undefined,
				within_days: options.withinDays as number | undefined,
				place: text(options.place),
				provider: text(options.provider),
				kind: list(options.kind),
			});
		}
		case 'item':
		case 'versions':
			return post({ id: text(get('itemId')) });
		case 'status': {
			const items = list(get('ids'));
			if (!items.length) throw new Error('Item IDs is empty: name at least one item');
			return post({ items });
		}
		case 'forget': {
			const named = present({
				items: list(get('items', '')),
				sessions: list(get('sessions', '')),
				refs: list(get('refs', '')),
			});
			if (!Object.keys(named).length) {
				throw new Error('Nothing to forget: name at least one item, session or ref');
			}
			return post(named);
		}
		case 'correct':
			return post({ ref: text(get('ref')), replacement: text(get('replacement')) });
		case 'summary':
		case 'sources':
		case 'deleteUser':
			return post({});
		default:
			throw new Error(`Unknown operation "${operation}"`);
	}
}

export function merged(operation: string, pages: IDataObject[]): IDataObject {
	const { key } = PAGED[operation];
	const all = pages.flatMap((p) => (Array.isArray(p[key]) ? (p[key] as IDataObject[]) : []));
	return { ...pages[0], [key]: all, next: null };
}

const BREAK = /\s*[\r\n]\s*/g;

export function context(answer: IDataObject, maxChars: number): string {
	const memories = Array.isArray(answer.memories) ? (answer.memories as IDataObject[]) : [];
	const notes = Array.isArray(answer.notes) ? answer.notes.map(String) : [];
	const head = notes.length ? `${notes.join('\n')}\n\n` : '';
	let out = '';
	for (const memory of memories) {
		const date = memory.type === 'excerpt' && memory.date ? String(memory.date).slice(0, 10) : '';
		const text = String(memory.text ?? '')
			.trim()
			.replace(BREAK, ' ');
		const line = `- ${date ? `${date}: ` : ''}${text}`;
		const grown = `${out || head}${out ? '\n' : ''}${line}`;
		if (grown.length > maxChars) break;
		out = grown;
	}
	return out;
}

export function shaped(operation: string, answer: IDataObject, get: Get): IDataObject {
	if (operation !== 'search') return answer;
	const options = (get('searchOptions', {}) ?? {}) as IDataObject;
	const length = Number(options.contextLength ?? 4000) || 4000;
	return { context: context(answer, length), ...answer };
}
