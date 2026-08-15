
import sys
import os

# Set current working directory to the isolated sandbox workspace
os.chdir(r"C:\work\ROSE\Mark-L\sandboxes\test_projects\skill_test_1786794036_ffe7e2")


SKILL_META = {'name': 'test_isolated_ping', 'description': 'ping', 'version': '1.0.0'}
def run(**kwargs): return 'pong_isolated'


if __name__ == "__main__":
    try:
        assert 'SKILL_META' in globals(), "Missing SKILL_META definition"
        assert 'run' in globals(), "Missing run() entrypoint function"
        res = run(**{})
        print("SANDBOX_SUCCESS_OUTPUT:", res)
    except Exception as e:
        import traceback
        print("SANDBOX_ERROR_TRACE:", traceback.format_exc(), file=sys.stderr)
        sys.exit(1)
