import docker
import os

client = docker.from_env()

def test_sandbox():
    print("Testing connection to Docker...")
    try:
        # Try to run a simple command inside our new image
        container = client.containers.run(
            image="excel-safe-box",
            command="python -c 'print(\"Hello from inside the Sandbox!\")'",
            remove=True
        )
        print(f"RESULT: {container.decode().strip()}")
        print("✅ Docker is working perfectly with Python!")
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    test_sandbox()