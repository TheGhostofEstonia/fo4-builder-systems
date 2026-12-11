import json, collections, sys
r = json.load(open(sys.argv[1]))
print(len(r), collections.Counter(x['status'] for x in r))
for x in r:
    if x['status'] != 'unchanged':
        print(x['file'][45:], x['status'], x['before_mb'], '->', x.get('after_mb'), 'backups', x.get('orphan_backups'),
              'purged', x.get('purged'), x.get('problems'), x.get('missing_images'), (x.get('error') or '')[-400:])
