from service_kit.publisher import main

from loyalty.config import LoyaltyPublisherSettings

if __name__ == "__main__":
    main("loyalty", LoyaltyPublisherSettings())
