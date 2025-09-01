
# Neo4j bundling hook
import os
import sys
import shutil
import logging
import platform

def setup_logging():
    # Configure logging
    log_format = "[INFO] %(message)s"
    logging.basicConfig(level=logging.INFO, format=log_format)
    logger = logging.getLogger()
    return logger

logger = setup_logging()
logger.info("Initializing Neo4j bundling hook")

# Find the correct app path based on platform and frozen state
if getattr(sys, 'frozen', False):
    if sys.platform == 'darwin':  # macOS
        # macOS app bundles have a different structure
        # Use the environment variable from the app hook if available
        APP_PATH = os.environ.get('RA_APP_PATH')
        if not APP_PATH:
            bundle_base = os.path.dirname(os.path.dirname(os.path.dirname(sys.executable)))
            APP_PATH = bundle_base
            logger.info(f"Using bundle base path for Neo4j: {APP_PATH}")
    else:
        APP_PATH = os.path.dirname(sys.executable)
        logger.info(f"Using executable directory for Neo4j: {APP_PATH}")
    
    # Note: Neo4j paths will be handled by main.py using stable data paths
    # This hook should not create Neo4j directories in the app path
    logger.info("Neo4j directories will be created in stable data paths by main.py")
    
    # Set environment variables for Neo4j
    os.environ['NEO4J_BUNDLED'] = 'True'
    
    # Add JRE directory for Neo4j
    JRE_PATH = os.path.join(APP_PATH, 'jre')
    os.makedirs(JRE_PATH, exist_ok=True)
    os.environ['NEO4J_JRE_PATH'] = JRE_PATH
    
    logger.info(f"Neo4j environment setup complete")
