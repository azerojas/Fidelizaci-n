from service_kit.publisher import main

from identity.config import IdentityPublisherSettings

if __name__ == "__main__":
    main("identity", IdentityPublisherSettings())
