import sys

import pandas as pd
import numpy as np
import requests
import sklearn
import streamlit

from apify_client import ApifyClient
from exa_py import Exa
from dotenv import load_dotenv


print("Python:", sys.version)
print("Pandas:", pd.__version__)
print("NumPy:", np.__version__)
print("Scikit-learn:", sklearn.__version__)
print("Requests: Working")
print("Apify: Imported successfully")
print("Exa: Imported successfully")
print("Streamlit: Imported successfully")
print("Dotenv: Imported successfully")


print("\nPhase 1 environment setup completed!")