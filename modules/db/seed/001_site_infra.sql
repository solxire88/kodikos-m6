-- Dev site, one camera, two readers, two zones. Idempotent.
INSERT INTO site (site_id, name) VALUES ('site-dev', 'Development barn')
ON CONFLICT DO NOTHING;

INSERT INTO camera (site_id, cam_id, name, rtsp_path, live_stream)
VALUES ('site-dev', 'cam1', 'Feed alley dome', 'cam1', 'cam1')
ON CONFLICT DO NOTHING;

INSERT INTO reader (site_id, reader_id, kind, tag_type) VALUES
    ('site-dev', 'reader-feed-1', 'feed_fence', 'uhf_epc'),
    ('site-dev', 'reader-gate-1', 'gate', 'uhf_epc')
ON CONFLICT DO NOTHING;

INSERT INTO zone (site_id, name, cam_id, roi, reader_id) VALUES
    ('site-dev', 'feed_alley', 'cam1', '[[0.0,0.0],[1.0,0.0],[1.0,0.45],[0.0,0.45]]', 'reader-feed-1'),
    ('site-dev', 'gate', 'cam1', '[[0.7,0.5],[1.0,0.5],[1.0,1.0],[0.7,1.0]]', 'reader-gate-1')
ON CONFLICT DO NOTHING;
