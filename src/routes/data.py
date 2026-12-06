from fastapi import FastAPI , APIRouter , Depends , UploadFile,status,Request
from fastapi.responses import JSONResponse
import os
from helpers.config import get_settings,Settings
from controllers import DataController , ProjectController , ProcessController
from models import ResponseSignal
import aiofiles
import logging
logger = logging.getLogger('uvicorn.error')
from .schemes.data import ProcessRequest
from models.ProjectModel import ProjectModel
from models.ChunkModel import ChunkModel
from models.AssetModel import AssetModel
from models.schemes import ChunkData , Asset
from models.enums.AssetType_Enums import AssetTypeEnum
from controllers.RagController import RagController
from tasks.file_processing import process_project_files

data_router = APIRouter(
    prefix = "/api/v1/data",
    tags = ["api_v1" ,"data"]
)

@data_router.post("/upload/{project_id}")
async def upload_data(request:Request,project_id : int , file : UploadFile
                    ,app_sett:Settings=Depends(get_settings)):

    project_model =await ProjectModel.create_instance(
        db_client=request.app.db_client
    )

    project = await project_model.get_project_or_create_one(
        project_id=project_id
    )

    
    datac_controller=DataController()
    is_valid , Signal= datac_controller.validation_upload_file(file=file)

    if not is_valid:
        return JSONResponse(
            status_code = status.HTTP_400_BAD_REQUEST,
            content ={
                "signal" : Signal
                }
        )
    
    project_dir_path =ProjectController().project_path(project_id = project_id)
    file_path , file_id= datac_controller.generate_unique_filepath(
        orig_filename=file.filename,
        project_path=project_dir_path
    )
    try:
        async with aiofiles.open(file_path, "wb") as f:
            while chunk := await file.read(app_sett.FILE_CHUNCK_SIZE):
                await f.write(chunk)
    except Exception as e:

        logger.error(f"Error while uploading file: {e}")

        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": ResponseSignal.FILE_UPLOAD_FAILED.value
            }
        )

    #store the assests into database 
    asset_model = await AssetModel.create_instance(
        db_client = request.app.db_client
    )
    asset_resource = Asset(
        asset_project_id=project.project_id,
        asset_type= AssetTypeEnum.FILE.value,
        asset_name = file_id,
        asset_size=os.path.getsize(file_path)
    )
    asset_record=await asset_model.create_asset(asset=asset_resource)


    return JSONResponse(
            content={
                "signal": ResponseSignal.FILE_UPLOAD_SUCCESS.value,
                "file_id" : str(asset_record.asset_id),
                # "project_id": str(project._id)
            }
        )

@data_router.post("/process/{project_id}")
async def process_endpoint(project_id:int , process_request :ProcessRequest,request:Request):
    # file_id = process_request.file_id
    chunk_size = process_request.chunk_size
    overlap_size = process_request.overlap_size
    do_reset = process_request.do_reset



    task = process_project_files.delay(
        project_id=project_id,
        file_id=process_request.file_id,
        chunk_size=chunk_size,
        overlap_size=overlap_size,
        do_reset=do_reset,
    )

    return JSONResponse(
        content={
            "signal": ResponseSignal.PROCESSING_SUCCESS.value,
            "task_id": task.id
        }
    )


    project_model =await ProjectModel.create_instance(
        db_client=request.app.db_client
    )

    project = await project_model.get_project_or_create_one(
        project_id=project_id
    )

    rag_controller = RagController(
        vectordb_client=request.app.vectordb_client,
        generation_client=request.app.generation_client,
        embedding_client=request.app.embedding_client,
        template_parser=request.app.template_parser,
    )

    asset_model = await AssetModel.create_instance(
        db_client = request.app.db_client
        )
    project_files_ids = {}
    if process_request.file_id:
        asset_record = await asset_model.get_asset_record(
            asset_project_id=project.project_id,
            asset_name=process_request.file_id
        )
        if asset_record is None :
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "signal":ResponseSignal.FILE_ID_ERROR.value, 
                }
                )

        project_files_ids = {
            asset_record.asset_id : asset_record.asset_name
        }
    else:

        project_files = await asset_model.get_all_project_assets(
            asset_project_id=project.project_id,
            asset_type=AssetTypeEnum.FILE.value,
        )
        project_files_ids={
            record.asset_id :record.asset_name
            for record in project_files
        }
    if len(project_files_ids) == 0:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal":ResponseSignal.NO_FILES_ERROR.value, 
            }
        )


    process_controller = ProcessController(project_id=project_id)


    chunk_model=await ChunkModel.create_instance(
        db_client=request.app.db_client
        )
        
    if do_reset == 1:
        collection_name = rag_controller.create_collection_name(project_id=project.project_id)

        _= await request.app.vectordb_client.delete_collection(collection_name=collection_name)
        _ = await chunk_model.delete_chunks_by_project_id(
            project_id=project.project_id
            )

        
    no_records = 0
    no_files = 0

    for asset_id,file_id in project_files_ids.items():
        file_content = process_controller.get_file_content(file_id = file_id)
        logger.info(f"File ID: {file_id}")
        logger.info(f"File content type: {type(file_content)}")
        logger.info(
            f"File content length: {len(file_content) if file_content else 0}"
)

        if file_content is None : 
            logger.error(f"Error while processing file: {file_id}")
            continue


        file_chunks = process_controller.process_file_content(
            file_id=file_id,
            file_content=file_content,
            chunk_size=chunk_size ,
            overlap_size=overlap_size
        )
        logger.info(f"Generated chunks: {len(file_chunks) if file_chunks else 0}")
        if file_chunks is None or len(file_chunks) == 0:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "signal": ResponseSignal.PROCESSING_FAILED.value
                }
            )

        file_chunks_records=[
            ChunkData(
                chunk_text = chunk.page_content,
                chunk_metadata=chunk.metadata,
                chunk_order = i+1,
                chunk_project_id= project.project_id,
                chunk_asset_id=asset_id
            )
            for i , chunk in enumerate(file_chunks)
        ]

        no_records += await chunk_model.insert_many_chunks(chunks=file_chunks_records)
        no_files +=1

    return JSONResponse(
        content={
            "signal":ResponseSignal.PROCESSING_SUCCESS.value,
            "inserted_chunks":no_records,
            "Processed_files":no_files
        }
    )

